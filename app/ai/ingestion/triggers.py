"""
Safe lifecycle triggers for AI ingestion synchronization.
Never breaks core NetDocVault document operations when AI is disabled or Qdrant is offline.
"""
import logging
from typing import Optional

from flask import current_app
from models import db, Document, DocumentVersion, DocChunk, IngestionJob
from app.ai.config import get_ai_setting, _as_bool
from app.ai.retrieval.qdrant_store import QdrantStore, chunk_uuid_str
from app.ai.retrieval.fts5_store import sync_fts_delete

logger = logging.getLogger('netdocvault.ai.triggers')


def _get_qdrant() -> QdrantStore:
    return QdrantStore(
        url=get_ai_setting('QDRANT_URL', 'http://qdrant:6333'),
        collection_name=get_ai_setting('QDRANT_COLLECTION', 'netdocvault_chunks'),
    )


def enqueue_ingestion_job_safe(
    document: Document,
    version: DocumentVersion,
    force_requeue: bool = False,
) -> Optional[IngestionJob]:
    """Idempotently enqueue an ingestion job for (version_id, pipeline_version)."""
    if not document or not version or document.is_deleted or not document.ai_indexable:
        return None

    pipe_ver = get_ai_setting('AI_PIPELINE_VERSION', 'v1')
    try:
        existing = IngestionJob.query.filter_by(
            version_id=version.id,
            pipeline_version=pipe_ver,
        ).first()
        if existing:
            if force_requeue or existing.status in ('failed', 'skipped'):
                existing.status = 'queued'
                existing.attempts = 0
                existing.error_code = None
                existing.error_message = None
                existing.locked_by = None
                existing.locked_at = None
                existing.finished_at = None
                db.session.commit()
            return existing

        job = IngestionJob(
            document_id=document.id,
            version_id=version.id,
            status='queued',
            attempts=0,
            pipeline_version=pipe_ver,
        )
        db.session.add(job)
        db.session.commit()
        return job
    except Exception as exc:
        db.session.rollback()
        logger.warning('enqueue_ingestion_job_safe failed cleanly: %s', exc)
        return None


def deactivate_document_index_safe(document: Document) -> None:
    """Deactivate all chunks in SQL, FTS5, and Qdrant (on soft delete or ai_indexable=False)."""
    if not document:
        return
    try:
        active_chunks = DocChunk.query.filter_by(document_id=document.id, is_active=True).all()
        if active_chunks:
            sync_fts_delete(active_chunks)
            for c in active_chunks:
                c.is_active = False
            db.session.commit()

        # Mark queued jobs skipped so worker does not re-index a deleted/excluded doc
        queued = IngestionJob.query.filter(
            IngestionJob.document_id == document.id,
            IngestionJob.status.in_(['queued']),
        ).all()
        for j in queued:
            j.status = 'skipped'
        if queued:
            db.session.commit()
    except Exception as exc:
        db.session.rollback()
        logger.warning('SQL deactivation failed cleanly: %s', exc)

    if _as_bool(get_ai_setting('AI_ENABLED', False), False):
        try:
            _get_qdrant().set_payload_by_filter(
                [{'key': 'document_id', 'match': {'value': document.id}}],
                {'is_active': False},
            )
        except Exception as exc:
            logger.warning('Qdrant deactivation skipped (offline/error): %s', exc)


def sync_document_metadata_change_safe(document: Document) -> None:
    """Sync classification or ai_indexable changes without re-embedding existing active chunks."""
    if not document:
        return

    if document.is_deleted or not document.ai_indexable:
        deactivate_document_index_safe(document)
        return

    # Check if active version already has chunks in SQL
    if document.current_version_id:
        existing_chunks = DocChunk.query.filter_by(
            document_id=document.id,
            version_id=document.current_version_id,
        ).all()
        if existing_chunks:
            # Re-activate if previously deactivated or sync classification
            inactive = [c for c in existing_chunks if not c.is_active]
            if inactive:
                from app.ai.retrieval.fts5_store import sync_fts_insert
                for c in inactive:
                    c.is_active = True
                sync_fts_insert(inactive)
                db.session.commit()

            if _as_bool(get_ai_setting('AI_ENABLED', False), False):
                try:
                    point_ids = [chunk_uuid_str(c.public_id) for c in existing_chunks]
                    _get_qdrant().set_payload_for_points(
                        point_ids,
                        {
                            'is_active': True,
                            'classification': document.classification,
                            'category_id': document.category_id,
                        },
                    )
                except Exception as exc:
                    logger.warning('Qdrant metadata sync failed cleanly: %s', exc)
        else:
            ver = db.session.get(DocumentVersion, document.current_version_id)
            if ver:
                enqueue_ingestion_job_safe(document, ver, force_requeue=True)


def retry_ingestion_job(job_id: int) -> bool:
    """Reset a failed job back to queued status."""
    job = db.session.get(IngestionJob, job_id)
    if not job:
        return False
    job.status = 'queued'
    job.attempts = 0
    job.error_code = None
    job.error_message = None
    job.locked_by = None
    job.locked_at = None
    job.finished_at = None
    db.session.commit()
    return True


def enqueue_reindex_all() -> int:
    """Enqueue active current versions of all indexable non-deleted documents."""
    docs = Document.query.filter(
        Document.is_deleted.is_(False),
        Document.ai_indexable.is_(True),
        Document.current_version_id.isnot(None),
    ).all()
    count = 0
    for doc in docs:
        ver = db.session.get(DocumentVersion, doc.current_version_id)
        if ver and enqueue_ingestion_job_safe(doc, ver, force_requeue=True):
            count += 1
    return count
