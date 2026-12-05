"""
Hybrid retrieval combining Qdrant dense search + SQLite FTS5 keyword search
via Reciprocal Rank Fusion (RRF), optional Reranker, context token budgeting,
and strict post-retrieval SQL RBAC + active-version verification.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from models import db, DocChunk, Document, DocumentVersion
from app.ai.config import get_ai_setting, _as_int, _as_bool, CLASSIFICATION_LEVELS
from app.ai.providers import (
    get_embedding_provider,
    get_reranker_provider,
    EmbeddingProvider,
    RerankerProvider,
    ProviderError,
)
from app.ai.retrieval.qdrant_store import QdrantStore
from app.ai.retrieval.fts5_store import search_fts


@dataclass
class RetrievedChunk:
    chunk: DocChunk
    document: Document
    version: DocumentVersion
    score: float
    dense_score: float = 0.0
    fts_score: float = 0.0
    rrf_score: float = 0.0


def reciprocal_rank_fusion(
    dense_hits: List[Dict],
    fts_hits: List[Dict],
    k: int = 60,
) -> Dict[int, Dict[str, float]]:
    """Fuse dense and FTS5 ranked lists with RRF and compute normalized relevance confidence."""
    fused: Dict[int, Dict[str, float]] = {}

    for rank_idx, item in enumerate(dense_hits, start=1):
        cid = item['chunk_id']
        entry = fused.setdefault(cid, {'rrf': 0.0, 'dense': 0.0, 'fts': 0.0})
        entry['rrf'] += 1.0 / (k + rank_idx)
        entry['dense'] = max(entry['dense'], float(item.get('score', 0.0)))

    for rank_idx, item in enumerate(fts_hits, start=1):
        cid = item['chunk_id']
        entry = fused.setdefault(cid, {'rrf': 0.0, 'dense': 0.0, 'fts': 0.0})
        entry['rrf'] += 1.0 / (k + rank_idx)
        entry['fts'] = max(entry['fts'], float(item.get('score', 0.0)))

    # Normalize combined confidence in [0, 1]
    max_single_rrf = 1.0 / (k + 1)
    for cid, entry in fused.items():
        # Strongest direct relevance signal boosted proportionally when RRF ranks agree
        # (never let an empty/weak hit clear the threshold purely via rank=1 bonus).
        rrf_boost = min(1.0, entry['rrf'] / (2.0 * max_single_rrf))
        best_signal = max(entry['dense'], entry['fts'])
        agreement_bonus = 0.12 if (entry['dense'] > 0 and entry['fts'] > 0) else 0.0
        entry['confidence'] = min(1.0, best_signal * (1.0 + 0.25 * rrf_boost + agreement_bonus))

    return fused


def retrieve_hybrid_chunks(
    query: str,
    allowed_doc_ids: List[int],
    user_clearance: int,
    top_k_dense: Optional[int] = None,
    top_k_fts: Optional[int] = None,
    top_n: Optional[int] = None,
    max_context_tokens: Optional[int] = None,
    embedding_provider: Optional[EmbeddingProvider] = None,
    qdrant_store: Optional[QdrantStore] = None,
    reranker_provider: Optional[RerankerProvider] = None,
) -> Tuple[List[RetrievedChunk], float]:
    """Retrieve and SQL-reverify top relevant chunks strictly within allowed_doc_ids.

    Returns (chunks_within_budget, highest_confidence_score).
    """
    if not allowed_doc_ids or not query.strip():
        return [], 0.0

    k_dense = top_k_dense or _as_int(get_ai_setting('AI_TOP_K_DENSE', 12), 12)
    k_fts = top_k_fts or _as_int(get_ai_setting('AI_TOP_K_FTS', 12), 12)
    n_limit = top_n or _as_int(get_ai_setting('AI_TOP_N_CONTEXT', 6), 6)
    token_budget = max_context_tokens or _as_int(get_ai_setting('AI_MAX_CONTEXT_TOKENS', 3000), 3000)

    embedder = embedding_provider or get_embedding_provider()
    qdrant = qdrant_store or QdrantStore(
        url=get_ai_setting('QDRANT_URL', 'http://qdrant:6333'),
        collection_name=get_ai_setting('QDRANT_COLLECTION', 'netdocvault_chunks'),
    )
    reranker = reranker_provider or get_reranker_provider()

    dense_hits: List[Dict] = []
    dense_error: Optional[Exception] = None
    try:
        query_vec = embedder.embed(query)
        dense_hits = qdrant.search_points(query_vec, allowed_doc_ids=allowed_doc_ids, top_k=k_dense)
    except ProviderError as exc:
        dense_error = exc

    fts_hits = search_fts(query, allowed_doc_ids=allowed_doc_ids, top_k=k_fts)

    # If BOTH dense failed and FTS returned nothing, surface service error
    if dense_error is not None and not fts_hits:
        raise dense_error

    fused_map = reciprocal_rank_fusion(dense_hits, fts_hits)
    if not fused_map:
        return [], 0.0

    candidate_ids = sorted(
        fused_map.keys(),
        key=lambda cid: (fused_map[cid]['rrf'], fused_map[cid]['confidence']),
        reverse=True,
    )

    # Mandatory SQL Re-verification: check chunk.is_active, current_version_id, not deleted, ai_indexable, clearance
    allowed_set = set(allowed_doc_ids)
    allowed_classifications = {
        label for label, lvl in CLASSIFICATION_LEVELS.items() if lvl <= user_clearance
    }

    rows = (
        db.session.query(DocChunk, Document, DocumentVersion)
        .join(Document, DocChunk.document_id == Document.id)
        .join(DocumentVersion, DocChunk.version_id == DocumentVersion.id)
        .filter(
            DocChunk.id.in_(candidate_ids),
            DocChunk.is_active.is_(True),
            DocChunk.version_id == Document.current_version_id,
            Document.is_deleted.is_(False),
            Document.ai_indexable.is_(True),
            Document.id.in_(allowed_set),
            Document.classification.in_(allowed_classifications),
        )
        .all()
    )

    row_by_cid: Dict[int, Tuple[DocChunk, Document, DocumentVersion]] = {
        chunk.id: (chunk, doc, ver) for chunk, doc, ver in rows
    }

    verified: List[RetrievedChunk] = []
    for cid in candidate_ids:
        if cid not in row_by_cid:
            continue
        chunk, doc, ver = row_by_cid[cid]
        scores = fused_map[cid]
        verified.append(
            RetrievedChunk(
                chunk=chunk,
                document=doc,
                version=ver,
                score=scores['confidence'],
                dense_score=scores['dense'],
                fts_score=scores['fts'],
                rrf_score=scores['rrf'],
            )
        )

    if not verified:
        return [], 0.0

    # Optional Reranker
    rerank_active = _as_bool(get_ai_setting('AI_RERANKER_ENABLED', False), False)
    if rerank_active or type(reranker).__name__ != 'NoopRerankerProvider':
        try:
            top_candidates = verified[: max(n_limit * 2, 12)]
            reranked = reranker.rerank(
                query=query,
                documents=[c.chunk.text for c in top_candidates],
                top_n=n_limit,
            )
            reordered: List[RetrievedChunk] = []
            for idx, r_score in reranked:
                if 0 <= idx < len(top_candidates):
                    item = top_candidates[idx]
                    item.score = float(r_score)
                    reordered.append(item)
            if reordered:
                verified = reordered
        except ProviderError:
            # Graceful fallback to RRF order if reranker is temporarily unavailable
            pass

    # Apply top-N and context token budget
    selected: List[RetrievedChunk] = []
    used_tokens = 0
    for item in verified:
        if len(selected) >= n_limit:
            break
        tok = item.chunk.token_count or max(1, len(item.chunk.text.split()))
        if selected and (used_tokens + tok > token_budget):
            continue
        selected.append(item)
        used_tokens += tok

    highest_score = max((item.score for item in selected), default=0.0)
    return selected, highest_score
