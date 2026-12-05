"""
Standalone background ingestion worker for NetDocVault AI.
Run via: `python -m app.ai.ingestion.worker`

Uses SQLite `BEGIN IMMEDIATE` for atomic job claiming without Redis,
recovers stale locks, and retries failed jobs up to 3 attempts with backoff.
"""
import logging
import os
import signal
import socket
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import text
from app import create_app
from models import db, Document, DocumentVersion, IngestionJob
from app.ai.config import get_ai_setting, _as_int, _as_float
from app.ai.providers import EmbeddingProvider, ProviderError
from app.ai.ingestion.parsers import IngestionParseError
from app.ai.ingestion.indexer import index_document_version
from app.ai.retrieval.qdrant_store import QdrantStore

logger = logging.getLogger('netdocvault.ai.worker')
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

MAX_ATTEMPTS = 3


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_naive_utc(val):
    """Normalize datetime or ISO timestamp string to naive UTC datetime."""
    if val is None:
        return None
    if isinstance(val, str):
        from datetime import datetime as _dt
        val = _dt.fromisoformat(val.replace('Z', '+00:00'))
    if getattr(val, 'tzinfo', None) is not None:
        offset = val.utcoffset()
        if offset is not None:
            val = val - offset
        return val.replace(tzinfo=None)
    return val


def reclaim_stale_locks(stale_sec: int = 600) -> int:
    """Reset jobs stuck in 'processing' beyond stale_sec back to 'queued'."""
    cutoff = _to_naive_utc(_utc_now()) - timedelta(seconds=stale_sec)
    processing_jobs = IngestionJob.query.filter(IngestionJob.status == 'processing').all()
    count = 0
    for job in processing_jobs:
        locked_at = _to_naive_utc(job.locked_at)
        if locked_at is not None and locked_at >= cutoff:
            continue
        if job.attempts >= MAX_ATTEMPTS:
            job.status = 'failed'
            job.error_code = 'STALE_LOCK_MAX_RETRIES'
            job.error_message = 'Job exceeded maximum retry attempts after worker lock timeout.'
            job.finished_at = _utc_now()
        else:
            job.status = 'queued'
        job.locked_by = None
        job.locked_at = None
        count += 1
    if count:
        db.session.commit()
    return count


def claim_next_job_atomic(worker_id: str) -> Optional[int]:
    """Atomically claim the oldest queued job using SQLite BEGIN IMMEDIATE."""
    now = _utc_now()
    is_sqlite = db.engine.dialect.name == 'sqlite'
    raw_conn = db.engine.raw_connection() if is_sqlite else None

    if is_sqlite and raw_conn is not None:
        try:
            cur = raw_conn.cursor()
            cur.execute('BEGIN IMMEDIATE')
            row = cur.execute(
                "SELECT id FROM ingestion_jobs WHERE status = 'queued' "
                "ORDER BY created_at ASC, id ASC LIMIT 1"
            ).fetchone()
            if not row:
                raw_conn.commit()
                return None
            job_id = row[0]
            sqlite_ts = _to_naive_utc(now).strftime('%Y-%m-%d %H:%M:%S.%f')
            cur.execute(
                "UPDATE ingestion_jobs "
                "SET status = 'processing', locked_by = ?, locked_at = ?, "
                "started_at = COALESCE(started_at, ?), attempts = attempts + 1 "
                "WHERE id = ? AND status = 'queued'",
                (worker_id, sqlite_ts, sqlite_ts, job_id),
            )
            claimed = cur.rowcount == 1
            raw_conn.commit()
            return job_id if claimed else None
        except Exception:
            try:
                raw_conn.rollback()
            except Exception:
                pass
            raise
        finally:
            raw_conn.close()

    # Non-SQLite fallback (e.g., PostgreSQL)
    job = (
        IngestionJob.query.filter_by(status='queued')
        .order_by(IngestionJob.created_at.asc(), IngestionJob.id.asc())
        .with_for_update(skip_locked=True)
        .first()
    )
    if not job:
        return None
    job.status = 'processing'
    job.locked_by = worker_id
    job.locked_at = now
    job.started_at = job.started_at or now
    job.attempts = (job.attempts or 0) + 1
    db.session.commit()
    return job.id


def process_single_job(
    job_id: int,
    embedding_provider: Optional[EmbeddingProvider] = None,
    qdrant_store: Optional[QdrantStore] = None,
) -> str:
    """Execute ingestion for a claimed IngestionJob ID and update final/retry state."""
    job = db.session.get(IngestionJob, job_id)
    if not job:
        return 'missing'

    doc = db.session.get(Document, job.document_id)
    ver = db.session.get(DocumentVersion, job.version_id)
    if not doc or not ver or doc.is_deleted or not doc.ai_indexable:
        job.status = 'skipped'
        job.locked_by = None
        job.locked_at = None
        job.finished_at = _utc_now()
        db.session.commit()
        return 'skipped'

    # Only index if version is still current_version_id of document
    if doc.current_version_id != ver.id:
        job.status = 'skipped'
        job.locked_by = None
        job.locked_at = None
        job.finished_at = _utc_now()
        db.session.commit()
        return 'skipped'

    try:
        outcome = index_document_version(
            doc,
            ver,
            pipeline_version=job.pipeline_version,
            embedding_provider=embedding_provider,
            qdrant_store=qdrant_store,
        )
        job.status = outcome  # 'indexed' | 'no_text' | 'skipped'
        job.error_code = None
        job.error_message = None
        job.locked_by = None
        job.locked_at = None
        job.finished_at = _utc_now()
        db.session.commit()
        return outcome
    except IngestionParseError as exc:
        # Permanent format/encryption error -> fail immediately without wasting retries
        ver.extract_status = 'failed'
        job.status = 'failed'
        job.error_code = exc.error_code
        job.error_message = exc.message
        job.locked_by = None
        job.locked_at = None
        job.finished_at = _utc_now()
        db.session.commit()
        return 'failed'
    except (ProviderError, Exception) as exc:
        err_code = 'PROVIDER_ERROR' if isinstance(exc, ProviderError) else 'INGESTION_ERROR'
        if job.attempts < MAX_ATTEMPTS:
            job.status = 'queued'
            job.error_code = err_code
            job.error_message = str(exc)[:500]
            job.locked_by = None
            job.locked_at = None
            db.session.commit()
            return 'retry_queued'
        ver.extract_status = 'failed'
        job.status = 'failed'
        job.error_code = err_code
        job.error_message = str(exc)[:500]
        job.locked_by = None
        job.locked_at = None
        job.finished_at = _utc_now()
        db.session.commit()
        return 'failed'


def process_next_job(
    worker_id: str = 'worker-local',
    embedding_provider: Optional[EmbeddingProvider] = None,
    qdrant_store: Optional[QdrantStore] = None,
) -> Optional[str]:
    """Reclaim stale locks, claim one queued job atomically, and process it."""
    stale_sec = _as_int(get_ai_setting('AI_WORKER_STALE_LOCK_SEC', 600), 600)
    reclaim_stale_locks(stale_sec=stale_sec)
    job_id = claim_next_job_atomic(worker_id)
    if job_id is None:
        return None
    return process_single_job(
        job_id,
        embedding_provider=embedding_provider,
        qdrant_store=qdrant_store,
    )


def run_worker_loop() -> None:
    """Main polling loop for standalone worker container."""
    app = create_app()
    worker_id = f'{socket.gethostname()}:{os.getpid()}'
    running = True

    def _stop(_sig, _frame):
        nonlocal running
        logger.info('Worker shutdown signal received.')
        running = False

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    with app.app_context():
        poll_interval = _as_float(get_ai_setting('AI_WORKER_POLL_INTERVAL', 3.0), 3.0)
        logger.info('NetDocVault AI Worker started (%s)', worker_id)
        while running:
            try:
                outcome = process_next_job(worker_id=worker_id)
                if outcome is None:
                    time.sleep(poll_interval)
                elif outcome == 'retry_queued':
                    time.sleep(1.5)
            except Exception as exc:
                logger.exception('Unexpected worker loop error: %s', exc)
                time.sleep(poll_interval)


if __name__ == '__main__':
    run_worker_loop()
