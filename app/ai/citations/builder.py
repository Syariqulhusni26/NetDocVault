"""
Server-side citation builder and snapshot mapper.
LLM NEVER generates document names, versions, or page numbers;
all citations are constructed strictly from verified SQL chunk metadata.
"""
from typing import Any, Dict, List
from flask import url_for
from models import DocChunk, Document, DocumentVersion, AIMessageCitation


def format_location_label(chunk: DocChunk, lang: str = 'id') -> str:
    """Format human-readable location label from chunk metadata."""
    loc = (chunk.location_type or 'page').lower()
    if loc == 'line_range':
        if chunk.line_start and chunk.line_end and chunk.line_end != chunk.line_start:
            return f'Baris {chunk.line_start}-{chunk.line_end}' if lang == 'id' else f'Lines {chunk.line_start}-{chunk.line_end}'
        if chunk.line_start:
            return f'Baris {chunk.line_start}' if lang == 'id' else f'Line {chunk.line_start}'
        return 'Konfigurasi Teks' if lang == 'id' else 'Text Config'

    if loc == 'sheet':
        sheet = chunk.sheet_name or 'Sheet 1'
        return f'Sheet {sheet}'

    if loc == 'visio_page':
        pg = chunk.page_start or 1
        return f'Halaman Visio {pg}' if lang == 'id' else f'Visio Page {pg}'

    # Default: 'page'
    if chunk.page_start and chunk.page_end and chunk.page_end != chunk.page_start:
        return f'Hlm {chunk.page_start}-{chunk.page_end}' if lang == 'id' else f'Pages {chunk.page_start}-{chunk.page_end}'
    if chunk.page_start:
        return f'Hlm {chunk.page_start}' if lang == 'id' else f'Page {chunk.page_start}'
    return 'Hlm 1' if lang == 'id' else 'Page 1'


def build_citation_payload(
    rank: int,
    chunk: DocChunk,
    doc: Document,
    ver: DocumentVersion,
    score: float,
    lang: str = 'id',
) -> Dict[str, Any]:
    """Construct verified citation dictionary for API JSON response & DB snapshot."""
    loc_label = format_location_label(chunk, lang=lang)
    page_anchor = f'#page={chunk.page_start}' if chunk.page_start else ''

    # Determine whether inline PDF viewer applies (original PDF or LibreOffice converted PDF)
    ext = (ver.original_filename.rsplit('.', 1)[-1].lower() if '.' in ver.original_filename else '')
    has_pdf_view = (ext == 'pdf') or bool(ver.render_pdf_path)

    try:
        detail_url = url_for('documents.detail', public_id=doc.public_id)
        viewer_url = (
            url_for('documents.view_version', public_id=doc.public_id, version_public_id=ver.public_id) + page_anchor
            if has_pdf_view
            else detail_url
        )
        download_url = url_for('documents.download', version_public_id=ver.public_id)
    except RuntimeError:
        detail_url = f'/dokumen/{doc.public_id}'
        viewer_url = f'/dokumen/{doc.public_id}/view/{ver.public_id}{page_anchor}' if has_pdf_view else detail_url
        download_url = f'/dokumen/download/{ver.public_id}'

    current_ver_num = doc.current_version.version_number if doc.current_version else ver.version_number
    is_current = (doc.current_version_id == ver.id)
    is_rendered_office = bool(ver.render_pdf_path and ext in ('docx', 'xlsx'))

    return {
        'rank': rank,
        'chunk_id': chunk.id,
        'chunk_public_id': chunk.public_id,
        'document_id': doc.id,
        'document_public_id': doc.public_id,
        'version_id': ver.id,
        'version_public_id': ver.public_id,
        'document_title': doc.title,
        'version_number': ver.version_number,
        'current_version_number': current_ver_num,
        'is_current_version': is_current,
        'location_type': chunk.location_type,
        'location_label': loc_label,
        'page_start': chunk.page_start,
        'page_end': chunk.page_end,
        'line_start': chunk.line_start,
        'line_end': chunk.line_end,
        'sheet_name': chunk.sheet_name,
        'section_path': chunk.section_path or '(Tanpa judul bab)',
        'heading': chunk.heading or '(Tanpa judul bab)',
        'is_ocr': bool(chunk.is_ocr),
        'is_rendered_office': is_rendered_office,
        'score': round(float(score), 4),
        'viewer_url': viewer_url,
        'detail_url': detail_url,
        'download_url': download_url,
    }


def serialize_snapshot_citation(cit: AIMessageCitation, lang: str = 'id') -> Dict[str, Any]:
    """Serialize stored AIMessageCitation snapshot with live version comparison indicator."""
    doc = cit.document
    ver = cit.version
    current_ver_num = doc.current_version.version_number if (doc and doc.current_version) else cit.version_number_snapshot
    is_current = bool(doc and cit.version_id and doc.current_version_id == cit.version_id and not doc.is_deleted)

    detail_url = f'/dokumen/{doc.public_id}' if doc else '#'
    download_url = f'/dokumen/download/{ver.public_id}' if ver else '#'
    ext = (ver.original_filename.rsplit('.', 1)[-1].lower() if (ver and '.' in ver.original_filename) else '')
    has_pdf_view = bool(ver and (ext == 'pdf' or ver.render_pdf_path))
    page_anchor = f'#page={cit.chunk.page_start}' if (cit.chunk and cit.chunk.page_start) else ''
    viewer_url = f'/dokumen/{doc.public_id}/view/{ver.public_id}{page_anchor}' if (doc and ver and has_pdf_view) else detail_url

    return {
        'rank': cit.rank,
        'document_title': cit.doc_title_snapshot,
        'version_number': cit.version_number_snapshot,
        'current_version_number': current_ver_num,
        'is_current_version': is_current,
        'location_label': cit.location_label_snapshot,
        'section_path': cit.section_path_snapshot,
        'score': round(float(cit.score), 4),
        'viewer_url': viewer_url,
        'detail_url': detail_url,
        'download_url': download_url,
        'document_deleted': bool(doc.is_deleted) if doc else True,
    }
