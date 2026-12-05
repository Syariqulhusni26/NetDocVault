"""
SQLite FTS5 synchronization and sanitized keyword search helper for `doc_chunks_fts`.
"""
import math
import re
from typing import Any, Dict, Iterable, List
from sqlalchemy import text
from models import db, DocChunk

_STOPWORDS = {
    # Indonesian
    'apa', 'apakah', 'bagaimana', 'bagaimanakah', 'berapa', 'siapa', 'dimana', 'di', 'mana',
    'kapan', 'mengapa', 'kenapa', 'yang', 'dan', 'atau', 'untuk', 'pada', 'ke', 'dari',
    'adalah', 'itu', 'ini', 'tersebut', 'jika', 'bila', 'dengan', 'dalam', 'oleh',
    'tolong', 'jelaskan', 'sebutkan', 'berikan', 'ringkas', 'semua', 'dokumen',
    # English
    'what', 'how', 'when', 'where', 'who', 'why', 'which', 'is', 'are', 'was', 'were',
    'the', 'a', 'an', 'and', 'or', 'for', 'to', 'of', 'in', 'on', 'with', 'from', 'by',
    'please', 'explain', 'list', 'summarize', 'all', 'documents', 'document', 'can', 'do',
}

# Match technical tokens (IPs, CIDRs, interfaces like Gi1/0/24, VLAN numbers, words)
_TOKEN_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/-]*')


def extract_query_terms(query: str) -> List[str]:
    """Extract meaningful search tokens preserving IP/CIDR/interface punctuation."""
    raw_tokens = _TOKEN_RE.findall(query or '')
    terms: List[str] = []
    seen = set()
    for tok in raw_tokens:
        cleaned = tok.strip('.,:;!?()[]{}"\'')
        if not cleaned or len(cleaned) < 2:
            continue
        low = cleaned.lower()
        # Keep pure numbers >= 2 digits (e.g. VLAN 204, Area 60) even if short
        if low in _STOPWORDS:
            continue
        if low not in seen:
            seen.add(low)
            terms.append(cleaned)
    return terms[:12]


def build_fts_match_expression(query: str) -> str:
    """Build a safe quoted OR query string for SQLite FTS5 MATCH."""
    terms = extract_query_terms(query)
    if not terms:
        return ''
    escaped = []
    for t in terms:
        safe = t.replace('"', '""')
        escaped.append(f'"{safe}"')
    return ' OR '.join(escaped)


def sync_fts_insert(chunks: Iterable[DocChunk]) -> None:
    """Insert DocChunk rows into SQLite FTS5 index."""
    if db.engine.dialect.name != 'sqlite':
        return
    for chunk in chunks:
        db.session.execute(
            text(
                "INSERT INTO doc_chunks_fts(rowid, text, heading, section_path) "
                "VALUES (:rowid, :text, :heading, :section_path)"
            ),
            {
                'rowid': chunk.id,
                'text': chunk.text,
                'heading': chunk.heading or '',
                'section_path': chunk.section_path or '',
            },
        )


def sync_fts_delete(chunks: Iterable[DocChunk]) -> None:
    """Delete DocChunk rows from SQLite FTS5 external-content index."""
    if db.engine.dialect.name != 'sqlite':
        return
    for chunk in chunks:
        try:
            db.session.execute(
                text(
                    "INSERT INTO doc_chunks_fts(doc_chunks_fts, rowid, text, heading, section_path) "
                    "VALUES ('delete', :rowid, :text, :heading, :section_path)"
                ),
                {
                    'rowid': chunk.id,
                    'text': chunk.text,
                    'heading': chunk.heading or '',
                    'section_path': chunk.section_path or '',
                },
            )
        except Exception:
            pass


def search_fts(
    query: str,
    allowed_doc_ids: List[int],
    top_k: int = 12,
) -> List[Dict[str, Any]]:
    """Run sanitized SQLite FTS5 keyword search restricted strictly to allowed_doc_ids."""
    if not allowed_doc_ids or db.engine.dialect.name != 'sqlite':
        return []

    match_expr = build_fts_match_expression(query)
    if not match_expr:
        return []

    # Safe integer list binding
    id_placeholders = ', '.join(f':doc_{i}' for i in range(len(allowed_doc_ids)))
    params: Dict[str, Any] = {'q': match_expr, 'limit': int(top_k)}
    for i, did in enumerate(allowed_doc_ids):
        params[f'doc_{i}'] = int(did)

    sql = text(
        f"""
        SELECT dc.id AS chunk_id,
               dc.document_id AS document_id,
               dc.version_id AS version_id,
               bm25(doc_chunks_fts) AS bm25_score,
               dc.text AS text,
               dc.heading AS heading,
               dc.section_path AS section_path
        FROM doc_chunks_fts
        JOIN doc_chunks dc ON dc.id = doc_chunks_fts.rowid
        JOIN documents d ON d.id = dc.document_id
        WHERE doc_chunks_fts MATCH :q
          AND dc.is_active = 1
          AND dc.version_id = d.current_version_id
          AND d.is_deleted = 0
          AND d.ai_indexable = 1
          AND d.id IN ({id_placeholders})
        ORDER BY bm25_score ASC
        LIMIT :limit
        """
    )

    rows = db.session.execute(sql, params).fetchall()
    terms = extract_query_terms(query)
    hits: List[Dict[str, Any]] = []
    for row in rows:
        bm25_raw = float(row.bm25_score or 0.0)
        # bm25 in SQLite FTS5 is negative (more negative = stronger match)
        bm25_pos = max(0.0, -bm25_raw)
        haystack = f'{row.heading or ""} {row.section_path or ""} {row.text or ""}'.lower()
        matched_terms = sum(1 for t in terms if t.lower() in haystack)
        term_ratio = (matched_terms / len(terms)) if terms else 0.0
        # Require meaningful term coverage so single coincidental keyword hits
        # on multi-term out-of-domain queries do not clear the relevance gate.
        bm25_norm = 1.0 - math.exp(-0.35 * bm25_pos)
        lexical_score = min(1.0, term_ratio * (0.55 + 0.45 * bm25_norm))
        hits.append({
            'chunk_id': int(row.chunk_id),
            'document_id': int(row.document_id),
            'version_id': int(row.version_id),
            'score': lexical_score,
        })
    return hits
