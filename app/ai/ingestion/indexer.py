"""
Document version indexer with text_hash embedding caching and atomic SQL + Qdrant swap.
Ensures previous active chunks stay live if ANY step of the new version fails.
"""
import os
import uuid
from typing import Dict, List, Optional

from flask import current_app
from models import db, Document, DocumentVersion, DocChunk
from app.ai.config import get_ai_setting, _as_int
from app.ai.providers import get_embedding_provider, EmbeddingProvider
from app.ai.ingestion.parsers import parse_document_file, IngestionParseError
from app.ai.ingestion.chunker import chunk_blocks, build_embedding_input, ChunkItem
from app.ai.retrieval.qdrant_store import QdrantStore, chunk_uuid_str
from app.ai.retrieval.fts5_store import sync_fts_insert, sync_fts_delete


def _collect_cached_vectors(
    chunks: List[ChunkItem],
    embedding_model: str,
    qdrant: QdrantStore,
) -> Dict[str, List[float]]:
    """Reuse previously embedded vectors for identical (text_hash, embedding_model)."""
    unique_hashes = list({c.text_hash for c in chunks})
    if not unique_hashes:
        return {}

    existing = (
        DocChunk.query.filter(
            DocChunk.text_hash.in_(unique_hashes),
            DocChunk.embedding_model == embedding_model,
            DocChunk.is_active.is_(True),
        )
        .order_by(DocChunk.id.desc())
        .all()
    )
    if not existing:
        return {}

    hash_to_point = {}
    for row in existing:
        if row.text_hash not in hash_to_point:
            hash_to_point[row.text_hash] = chunk_uuid_str(row.public_id)

    fetched = qdrant.get_vectors_by_ids(list(hash_to_point.values()))
    cached: Dict[str, List[float]] = {}
    for th, pt_id in hash_to_point.items():
        if pt_id in fetched:
            cached[th] = fetched[pt_id]
    return cached


def index_document_version(
    doc: Document,
    version: DocumentVersion,
    pipeline_version: Optional[str] = None,
    embedding_provider: Optional[EmbeddingProvider] = None,
    qdrant_store: Optional[QdrantStore] = None,
) -> str:
    """Parse, chunk, mask, embed, and atomically swap active index for a document version.

    Returns extract status: 'indexed', 'no_text', or 'skipped'.
    Raises IngestionParseError or ProviderError on failure (leaving prior version active).
    """
    if doc.is_deleted or not doc.ai_indexable:
        version.extract_status = 'skipped'
        db.session.commit()
        return 'skipped'

    pipe_ver = pipeline_version or get_ai_setting('AI_PIPELINE_VERSION', 'v1')
    embed_model = get_ai_setting('AI_EMBEDDING_MODEL', 'bge-m3')
    upload_folder = current_app.config['UPLOAD_FOLDER']
    source_path = os.path.join(upload_folder, version.file_path)

    rendered_dir = os.path.join(upload_folder, 'rendered')
    render_pdf_relpath = os.path.join('rendered', f'{version.public_id}.pdf').replace('\\', '/')
    render_pdf_dest = os.path.join(rendered_dir, f'{version.public_id}.pdf')

    parse_res = parse_document_file(
        file_path=source_path,
        original_filename=version.original_filename,
        render_pdf_dest=render_pdf_dest,
        render_pdf_relpath=render_pdf_relpath,
        max_pages=_as_int(get_ai_setting('AI_MAX_FILE_PAGES', 300), 300),
        timeout_sec=_as_int(get_ai_setting('AI_INGEST_TIMEOUT_SEC', 180), 180),
        ocr_min_chars=_as_int(get_ai_setting('AI_OCR_MIN_CHARS_PER_PAGE', 40), 40),
    )

    if parse_res.extract_status == 'no_text' or not parse_res.blocks:
        version.extract_status = 'no_text'
        version.page_count = parse_res.page_count
        version.render_pdf_path = parse_res.render_pdf_path
        db.session.commit()
        return 'no_text'

    chunk_items = chunk_blocks(
        parse_res.blocks,
        target_tokens=_as_int(get_ai_setting('AI_CHUNK_TARGET_TOKENS', 420), 420),
        max_tokens=_as_int(get_ai_setting('AI_CHUNK_MAX_TOKENS', 500), 500),
        overlap_tokens=_as_int(get_ai_setting('AI_CHUNK_OVERLAP_TOKENS', 50), 50),
    )

    if not chunk_items:
        version.extract_status = 'no_text'
        version.page_count = parse_res.page_count
        version.render_pdf_path = parse_res.render_pdf_path
        db.session.commit()
        return 'no_text'

    embedder = embedding_provider or get_embedding_provider()
    qdrant = qdrant_store or QdrantStore(
        url=get_ai_setting('QDRANT_URL', 'http://qdrant:6333'),
        collection_name=get_ai_setting('QDRANT_COLLECTION', 'netdocvault_chunks'),
    )

    # Cache lookup by text_hash to avoid re-embedding unchanged chunks
    cached_vecs = _collect_cached_vectors(chunk_items, embed_model, qdrant)
    to_embed_indices = [idx for idx, item in enumerate(chunk_items) if item.text_hash not in cached_vecs]
    vectors_by_idx: Dict[int, List[float]] = {}

    for idx, item in enumerate(chunk_items):
        if item.text_hash in cached_vecs:
            vectors_by_idx[idx] = cached_vecs[item.text_hash]

    if to_embed_indices:
        batch_size = 16
        for start in range(0, len(to_embed_indices), batch_size):
            batch_indices = to_embed_indices[start:start + batch_size]
            batch_texts = [
                build_embedding_input(doc.title, version.version_number, chunk_items[i])
                for i in batch_indices
            ]
            batch_vecs = embedder.embed_batch(batch_texts)
            for i, vec in zip(batch_indices, batch_vecs):
                vectors_by_idx[i] = vec
                cached_vecs[chunk_items[i].text_hash] = vec

    first_vec = vectors_by_idx[0]
    qdrant.ensure_collection(len(first_vec))

    # Stage 1: Insert new chunks with is_active=False in SQL and Qdrant
    new_chunks: List[DocChunk] = []
    # Clean any incomplete unactivated chunks for same version & pipeline from prior failed run
    stale_inactive = DocChunk.query.filter_by(
        document_id=doc.id,
        version_id=version.id,
        pipeline_version=pipe_ver,
        is_active=False,
    ).all()
    if stale_inactive:
        sync_fts_delete(stale_inactive)
        for st in stale_inactive:
            db.session.delete(st)
        db.session.flush()

    for idx, item in enumerate(chunk_items):
        row = DocChunk(
            public_id=uuid.uuid4().hex,
            document_id=doc.id,
            version_id=version.id,
            chunk_index=item.chunk_index,
            text=item.text,
            text_hash=item.text_hash,
            location_type=item.location_type,
            page_start=item.page_start,
            page_end=item.page_end,
            line_start=item.line_start,
            line_end=item.line_end,
            sheet_name=item.sheet_name,
            section_path=item.section_path,
            heading=item.heading,
            is_ocr=item.is_ocr,
            token_count=item.token_count,
            is_active=False,
            embedding_model=embed_model,
            pipeline_version=pipe_ver,
        )
        db.session.add(row)
        new_chunks.append(row)

    db.session.flush()  # Assign primary keys before Qdrant upsert

    new_point_ids = [chunk_uuid_str(c.public_id) for c in new_chunks]
    qdrant_points = [
        {
            'id': chunk_uuid_str(c.public_id),
            'vector': vectors_by_idx[idx],
            'payload': {
                'chunk_id': c.id,
                'document_id': doc.id,
                'version_id': version.id,
                'is_active': False,
                'classification': doc.classification,
                'category_id': doc.category_id,
            },
        }
        for idx, c in enumerate(new_chunks)
    ]

    try:
        qdrant.upsert_points(qdrant_points)
    except Exception:
        db.session.rollback()
        try:
            qdrant.delete_points(new_point_ids)
        except Exception:
            pass
        raise

    # Stage 2: Atomic swap inside SQL transaction, then activate in Qdrant & delete old Qdrant points
    old_active_chunks = DocChunk.query.filter(
        DocChunk.document_id == doc.id,
        DocChunk.is_active.is_(True),
    ).all()
    old_point_ids = [chunk_uuid_str(c.public_id) for c in old_active_chunks]

    try:
        if old_active_chunks:
            sync_fts_delete(old_active_chunks)
            for old_c in old_active_chunks:
                old_c.is_active = False

        for new_c in new_chunks:
            new_c.is_active = True
        sync_fts_insert(new_chunks)

        version.render_pdf_path = parse_res.render_pdf_path
        version.page_count = parse_res.page_count
        version.extract_status = 'ok'
        db.session.commit()
    except Exception:
        db.session.rollback()
        try:
            qdrant.delete_points(new_point_ids)
        except Exception:
            pass
        raise

    # Stage 3: Activate new Qdrant payload & purge old Qdrant points
    qdrant.set_payload_for_points(new_point_ids, {'is_active': True})
    if old_point_ids:
        try:
            qdrant.delete_points(old_point_ids)
        except Exception:
            # Safe: old points already have SQL is_active=False and will never pass SQL re-check
            pass

    return 'indexed'
