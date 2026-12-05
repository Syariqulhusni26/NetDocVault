"""
Multi-format document parsers for NetDocVault AI ingestion pipeline.
Supports: PDF (PyMuPDF + pdfplumber + Tesseract OCR ind+eng),
DOCX/XLSX (LibreOffice headless -> PDF, with python-docx/openpyxl fallback),
TXT/CFG/CONF/YAML/YML/JSON/LOG/INI (line_range + config block splitting),
VSDX (XML shape text), PNG/JPG (OCR).
"""
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple


class IngestionParseError(Exception):
    """Structured parse error with machine-readable error_code."""

    def __init__(self, error_code: str, message: str):
        super().__init__(message)
        self.error_code = error_code
        self.message = message


@dataclass
class ExtractedBlock:
    text: str
    block_type: str = 'paragraph'  # paragraph | table | config | ocr | visio
    heading: str = '(Tanpa judul bab)'
    section_path: str = '(Tanpa judul bab)'
    location_type: str = 'page'  # page | line_range | sheet | visio_page
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    sheet_name: Optional[str] = None
    is_ocr: bool = False
    table_header: Optional[str] = None
    table_rows: Optional[List[str]] = None


@dataclass
class ParseResult:
    blocks: List[ExtractedBlock] = field(default_factory=list)
    page_count: Optional[int] = None
    render_pdf_path: Optional[str] = None
    extract_status: str = 'ok'  # ok | no_text
    warnings: List[str] = field(default_factory=list)


_HEADING_NUMBERED_RE = re.compile(
    r'^(?:(?:BAB|Bab|CHAPTER|Chapter|Bagian|Section)\s+[A-Z0-9IVX]+(?:\.\d+)*[:.\s-]+.+|\d+(?:\.\d+){0,3}\s+[A-Za-zÀ-ÿ].{2,80})$'
)
_CONFIG_BLOCK_START_RE = re.compile(
    r'^(?:interface\s+\S+|router\s+\S+|vlan\s+\d+|ip\s+access-list\s+\S+|access-list\s+\S+|\[[^\]]+\]|[A-Za-z0-9_.-]+:\s*$)',
    re.IGNORECASE,
)


def _is_heuristic_heading(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 100:
        return False
    if _HEADING_NUMBERED_RE.match(s):
        return True
    # Short all-caps heading (ignoring purely numeric/punctuation)
    letters = [ch for ch in s if ch.isalpha()]
    if len(letters) >= 4 and len(s) <= 65 and s == s.upper() and not s.endswith('.'):
        return True
    return False


def _strip_repeating_headers_footers(pages_lines: List[List[str]]) -> List[List[str]]:
    """Remove top/bottom lines that appear on > 60% of pages (when pages >= 3)."""
    total = len(pages_lines)
    if total < 3:
        return pages_lines

    top_counts = Counter()
    bot_counts = Counter()
    for lines in pages_lines:
        non_empty = [ln.strip() for ln in lines if ln.strip()]
        for ln in non_empty[:2]:
            top_counts[ln] += 1
        for ln in non_empty[-2:]:
            bot_counts[ln] += 1

    threshold = total * 0.6
    repeated_top = {ln for ln, cnt in top_counts.items() if cnt > threshold and len(ln) <= 120}
    repeated_bot = {ln for ln, cnt in bot_counts.items() if cnt > threshold and len(ln) <= 120}

    cleaned_pages = []
    for lines in pages_lines:
        non_empty_indices = [i for i, ln in enumerate(lines) if ln.strip()]
        drop_indices = set()
        for idx in non_empty_indices[:2]:
            if lines[idx].strip() in repeated_top:
                drop_indices.add(idx)
        for idx in non_empty_indices[-2:]:
            if lines[idx].strip() in repeated_bot:
                drop_indices.add(idx)
        cleaned_pages.append([ln for i, ln in enumerate(lines) if i not in drop_indices])
    return cleaned_pages


def _format_table_rows(table: List[List[Optional[str]]]) -> Tuple[Optional[str], List[str]]:
    """Convert raw 2D table cells into clean header + row-by-row text with repeated column headers."""
    clean_rows = []
    for row in table or []:
        if not row:
            continue
        cells = [(str(c).replace('\n', ' ').strip() if c is not None else '') for c in row]
        if any(cells):
            clean_rows.append(cells)

    if not clean_rows:
        return None, []

    headers = clean_rows[0]
    header_label = ' | '.join(h or f'Col{i + 1}' for i, h in enumerate(headers))
    formatted_rows = []
    data_rows = clean_rows[1:] if len(clean_rows) > 1 else []
    if not data_rows:
        return header_label, [header_label]

    for row in data_rows:
        pairs = []
        for idx, val in enumerate(row):
            col_name = headers[idx] if idx < len(headers) and headers[idx] else f'Col{idx + 1}'
            pairs.append(f'{col_name}: {val or "-"}')
        formatted_rows.append(' | '.join(pairs))

    return header_label, formatted_rows


def _build_toc_map(toc: list, page_count: int) -> Dict[int, Tuple[str, str]]:
    """Map 1-based page numbers to (heading, section_path) from PDF TOC/outline."""
    if not toc:
        return {}
    stack: List[Tuple[int, str]] = []
    page_map: Dict[int, Tuple[str, str]] = {}
    sorted_toc = sorted(toc, key=lambda item: (int(item[2]), int(item[0])))

    current_idx = 0
    for page_num in range(1, page_count + 1):
        while current_idx < len(sorted_toc) and int(sorted_toc[current_idx][2]) <= page_num:
            level, title, _ = sorted_toc[current_idx]
            title_clean = str(title).strip()
            if title_clean:
                while stack and stack[-1][0] >= int(level):
                    stack.pop()
                stack.append((int(level), title_clean))
            current_idx += 1
        if stack:
            heading = stack[-1][1]
            section_path = ' > '.join(item[1] for item in stack)
            page_map[page_num] = (heading, section_path)
    return page_map


def _run_tesseract_ocr(png_bytes: bytes, lang: str = 'ind+eng') -> str:
    import pytesseract
    from PIL import Image

    img = Image.open(io.BytesIO(png_bytes))
    return pytesseract.image_to_string(img, lang=lang).strip()


def parse_pdf(
    file_path: str,
    max_pages: int = 300,
    ocr_min_chars: int = 40,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
    fallback_headings_by_page: Optional[Dict[int, Tuple[str, str]]] = None,
) -> ParseResult:
    """Parse PDF with PyMuPDF + pdfplumber tables + repeating header/footer strip + OCR for scan pages."""
    import fitz
    import pdfplumber

    if not os.path.exists(file_path):
        raise IngestionParseError('FILE_NOT_FOUND', f'File not found: {file_path}')

    try:
        doc = fitz.open(file_path)
    except Exception as exc:
        raise IngestionParseError('PDF_CORRUPTED', f'Cannot open PDF: {exc}') from exc

    try:
        if doc.is_encrypted or getattr(doc, 'needs_pass', False):
            raise IngestionParseError('PDF_ENCRYPTED', 'PDF is password-protected / encrypted')

        page_count = len(doc)
        if page_count > max_pages:
            raise IngestionParseError(
                'MAX_PAGES_EXCEEDED',
                f'PDF has {page_count} pages, exceeding limit of {max_pages}',
            )

        toc_map = _build_toc_map(doc.get_toc(simple=True), page_count)
        if not toc_map and fallback_headings_by_page:
            toc_map = fallback_headings_by_page

        raw_pages_lines = []
        for p_idx in range(page_count):
            page = doc[p_idx]
            text = page.get_text('text') or ''
            raw_pages_lines.append(text.splitlines())

        cleaned_pages = _strip_repeating_headers_footers(raw_pages_lines)

        # Extract tables via pdfplumber per page
        tables_by_page: Dict[int, List[Tuple[Optional[str], List[str]]]] = {}
        try:
            with pdfplumber.open(file_path) as plumber_doc:
                for p_idx, p_page in enumerate(plumber_doc.pages, start=1):
                    extracted = p_page.extract_tables() or []
                    for tbl in extracted:
                        hdr, rows = _format_table_rows(tbl)
                        if rows:
                            tables_by_page.setdefault(p_idx, []).append((hdr, rows))
        except Exception:
            pass

        blocks: List[ExtractedBlock] = []
        warnings: List[str] = []
        active_heading = '(Tanpa judul bab)'
        active_section = '(Tanpa judul bab)'
        ocr_runner = ocr_fn or _run_tesseract_ocr

        for p_idx in range(page_count):
            page_num = p_idx + 1
            if page_num in toc_map:
                active_heading, active_section = toc_map[page_num]

            page_lines = cleaned_pages[p_idx]
            joined = '\n'.join(page_lines).strip()
            is_ocr_page = False

            # OCR fallback if page text below threshold (scanned PDF)
            if len(joined) < ocr_min_chars and not tables_by_page.get(page_num):
                try:
                    pix = doc[p_idx].get_pixmap(matrix=fitz.Matrix(300 / 72, 300 / 72))
                    ocr_text = ocr_runner(pix.tobytes('png'))
                    if ocr_text and len(ocr_text.strip()) > len(joined):
                        joined = ocr_text.strip()
                        page_lines = joined.splitlines()
                        is_ocr_page = True
                except Exception as exc:
                    warnings.append(f'OCR skipped on page {page_num}: {exc}')

            # Split page lines by heuristic headings when no TOC heading changed
            buf: List[str] = []
            for ln in page_lines:
                stripped = ln.strip()
                if not is_ocr_page and stripped and page_num not in toc_map and _is_heuristic_heading(stripped):
                    if buf and '\n'.join(buf).strip():
                        blocks.append(
                            ExtractedBlock(
                                text='\n'.join(buf).strip(),
                                block_type='paragraph',
                                heading=active_heading,
                                section_path=active_section,
                                location_type='page',
                                page_start=page_num,
                                page_end=page_num,
                                is_ocr=False,
                            )
                        )
                    active_heading = stripped
                    active_section = stripped
                    buf = [ln]
                else:
                    buf.append(ln)

            if buf and '\n'.join(buf).strip():
                blocks.append(
                    ExtractedBlock(
                        text='\n'.join(buf).strip(),
                        block_type='ocr' if is_ocr_page else 'paragraph',
                        heading=active_heading,
                        section_path=active_section,
                        location_type='page',
                        page_start=page_num,
                        page_end=page_num,
                        is_ocr=is_ocr_page,
                    )
                )

            # Append extracted tables for this page
            for hdr, rows in tables_by_page.get(page_num, []):
                table_text = (f'[Tabel: {hdr}]\n' if hdr else '') + '\n'.join(rows)
                blocks.append(
                    ExtractedBlock(
                        text=table_text,
                        block_type='table',
                        heading=active_heading,
                        section_path=active_section,
                        location_type='page',
                        page_start=page_num,
                        page_end=page_num,
                        is_ocr=False,
                        table_header=hdr,
                        table_rows=rows,
                    )
                )

        if not any(b.text.strip() for b in blocks):
            return ParseResult(blocks=[], page_count=page_count, extract_status='no_text', warnings=warnings)

        return ParseResult(blocks=blocks, page_count=page_count, extract_status='ok', warnings=warnings)
    finally:
        doc.close()


def convert_to_pdf_libreoffice(
    input_path: str,
    output_pdf_path: str,
    timeout_sec: int = 180,
) -> str:
    """Convert DOCX/XLSX to PDF via LibreOffice headless with isolated per-job UserInstallation profile."""
    soffice_bin = shutil.which('soffice') or shutil.which('libreoffice')
    if not soffice_bin:
        raise FileNotFoundError('LibreOffice (soffice) binary not found')

    os.makedirs(os.path.dirname(output_pdf_path), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lo_profile_') as profile_dir, tempfile.TemporaryDirectory(prefix='lo_out_') as out_dir:
        profile_uri = 'file:///' + profile_dir.replace('\\', '/').lstrip('/')
        cmd = [
            soffice_bin,
            '--headless',
            '--norestore',
            '--nofirststartwizard',
            f'-env:UserInstallation={profile_uri}',
            '--convert-to',
            'pdf',
            '--outdir',
            out_dir,
            input_path,
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout_sec,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise IngestionParseError(
                'LIBREOFFICE_TIMEOUT',
                f'LibreOffice conversion timed out after {timeout_sec}s',
            ) from exc

        if proc.returncode != 0:
            err = proc.stderr.decode('utf-8', errors='replace')
            raise IngestionParseError('LIBREOFFICE_FAILED', f'LibreOffice conversion failed: {err[:300]}')

        base_name = os.path.splitext(os.path.basename(input_path))[0] + '.pdf'
        generated_pdf = os.path.join(out_dir, base_name)
        if not os.path.exists(generated_pdf):
            pdfs = [f for f in os.listdir(out_dir) if f.lower().endswith('.pdf')]
            if not pdfs:
                raise IngestionParseError('LIBREOFFICE_FAILED', 'LibreOffice did not produce a PDF file')
            generated_pdf = os.path.join(out_dir, pdfs[0])

        shutil.move(generated_pdf, output_pdf_path)
    return output_pdf_path


def _extract_docx_fallback(file_path: str) -> ParseResult:
    """Direct python-docx extraction when LibreOffice is unavailable."""
    import docx

    doc = docx.Document(file_path)
    blocks: List[ExtractedBlock] = []
    heading_stack: Dict[int, str] = {}
    current_heading = '(Tanpa judul bab)'
    current_section = '(Tanpa judul bab)'
    buf: List[str] = []

    def flush_buf():
        nonlocal buf
        text = '\n'.join(buf).strip()
        if text:
            blocks.append(
                ExtractedBlock(
                    text=text,
                    block_type='paragraph',
                    heading=current_heading,
                    section_path=current_section,
                    location_type='page',
                    page_start=1,
                    page_end=1,
                )
            )
        buf = []

    # Iterate document body elements in exact reading order (paragraphs + tables)
    from docx.oxml.text.paragraph import CT_P
    from docx.oxml.table import CT_Tbl
    from docx.text.paragraph import Paragraph
    from docx.table import Table

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            para = Paragraph(child, doc)
            txt = para.text.strip()
            if not txt:
                continue
            style_name = (para.style.name if para.style else '') or ''
            heading_match = re.match(r'^Heading\s+(\d+)$', style_name, re.IGNORECASE)
            if heading_match:
                flush_buf()
                lvl = int(heading_match.group(1))
                for k in list(heading_stack.keys()):
                    if k >= lvl:
                        del heading_stack[k]
                heading_stack[lvl] = txt
                current_heading = txt
                current_section = ' > '.join(heading_stack[k] for k in sorted(heading_stack.keys()))
            else:
                buf.append(txt)
        elif isinstance(child, CT_Tbl):
            flush_buf()
            tbl = Table(child, doc)
            raw_rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
            hdr, formatted = _format_table_rows(raw_rows)
            if formatted:
                table_text = (f'[Tabel: {hdr}]\n' if hdr else '') + '\n'.join(formatted)
                blocks.append(
                    ExtractedBlock(
                        text=table_text,
                        block_type='table',
                        heading=current_heading,
                        section_path=current_section,
                        location_type='page',
                        page_start=1,
                        page_end=1,
                        table_header=hdr,
                        table_rows=formatted,
                    )
                )

    flush_buf()
    if not any(b.text.strip() for b in blocks):
        return ParseResult(blocks=[], page_count=1, extract_status='no_text')
    return ParseResult(
        blocks=blocks,
        page_count=1,
        extract_status='ok',
        warnings=['LibreOffice unavailable: DOCX parsed directly without PDF page layout'],
    )


def parse_docx(
    file_path: str,
    render_pdf_dest: Optional[str] = None,
    render_pdf_relpath: Optional[str] = None,
    max_pages: int = 300,
    timeout_sec: int = 180,
) -> ParseResult:
    """Convert DOCX to PDF via LibreOffice for page numbers, falling back to python-docx if soffice absent."""
    if render_pdf_dest:
        try:
            convert_to_pdf_libreoffice(file_path, render_pdf_dest, timeout_sec=timeout_sec)
            result = parse_pdf(render_pdf_dest, max_pages=max_pages)
            result.render_pdf_path = render_pdf_relpath
            result.warnings.append('Nomor halaman DOCX mengacu pada PDF hasil konversi LibreOffice.')
            return result
        except FileNotFoundError:
            pass
    return _extract_docx_fallback(file_path)


def _extract_xlsx_fallback(file_path: str) -> ParseResult:
    """Direct openpyxl extraction per sheet with repeated column headers."""
    import openpyxl

    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    blocks: List[ExtractedBlock] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            raw_rows = []
            for row in ws.iter_rows(values_only=True):
                cells = [str(v).strip() if v is not None else '' for v in row]
                if any(cells):
                    raw_rows.append(cells)
            hdr, formatted = _format_table_rows(raw_rows)
            if formatted:
                table_text = (f'[Sheet: {sheet_name} | {hdr}]\n' if hdr else f'[Sheet: {sheet_name}]\n') + '\n'.join(formatted)
                blocks.append(
                    ExtractedBlock(
                        text=table_text,
                        block_type='table',
                        heading=sheet_name,
                        section_path=f'Sheet: {sheet_name}',
                        location_type='sheet',
                        sheet_name=sheet_name,
                        table_header=hdr,
                        table_rows=formatted,
                    )
                )
    finally:
        wb.close()

    if not any(b.text.strip() for b in blocks):
        return ParseResult(blocks=[], extract_status='no_text')
    return ParseResult(
        blocks=blocks,
        extract_status='ok',
        warnings=['LibreOffice unavailable: XLSX parsed directly per sheet'],
    )


def parse_xlsx(
    file_path: str,
    render_pdf_dest: Optional[str] = None,
    render_pdf_relpath: Optional[str] = None,
    max_pages: int = 300,
    timeout_sec: int = 180,
) -> ParseResult:
    """Convert XLSX to PDF via LibreOffice when available, else parse sheet-by-sheet via openpyxl."""
    if render_pdf_dest:
        try:
            convert_to_pdf_libreoffice(file_path, render_pdf_dest, timeout_sec=timeout_sec)
            result = parse_pdf(render_pdf_dest, max_pages=max_pages)
            result.render_pdf_path = render_pdf_relpath
            result.warnings.append('Nomor halaman XLSX mengacu pada PDF hasil konversi LibreOffice.')
            return result
        except FileNotFoundError:
            pass
    return _extract_xlsx_fallback(file_path)


def parse_text_config(file_path: str) -> ParseResult:
    """Parse TXT/CFG/CONF/YAML/YML/JSON/LOG/INI with exact line ranges and logical config blocks."""
    with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
        lines = f.read().splitlines()

    if not any(ln.strip() for ln in lines):
        return ParseResult(blocks=[], extract_status='no_text')

    blocks: List[ExtractedBlock] = []
    cur_lines: List[str] = []
    cur_start = 1
    cur_heading = '(Konfigurasi Umum)'

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        is_indented = line.startswith((' ', '\t'))
        if not is_indented and stripped and _CONFIG_BLOCK_START_RE.match(stripped) and cur_lines:
            text_val = '\n'.join(cur_lines).strip()
            if text_val:
                blocks.append(
                    ExtractedBlock(
                        text=text_val,
                        block_type='config',
                        heading=cur_heading,
                        section_path=cur_heading,
                        location_type='line_range',
                        line_start=cur_start,
                        line_end=idx - 1,
                    )
                )
            cur_lines = [line]
            cur_start = idx
            cur_heading = stripped.rstrip(':')
        else:
            if not cur_lines and stripped and _CONFIG_BLOCK_START_RE.match(stripped) and not is_indented:
                cur_heading = stripped.rstrip(':')
            cur_lines.append(line)

    if cur_lines:
        text_val = '\n'.join(cur_lines).strip()
        if text_val:
            blocks.append(
                ExtractedBlock(
                    text=text_val,
                    block_type='config',
                    heading=cur_heading,
                    section_path=cur_heading,
                    location_type='line_range',
                    line_start=cur_start,
                    line_end=len(lines),
                )
            )

    return ParseResult(blocks=blocks, extract_status='ok')


def parse_vsdx(file_path: str) -> ParseResult:
    """Extract shape text per Visio page from .vsdx archive."""
    if not zipfile.is_zipfile(file_path):
        raise IngestionParseError('VSDX_CORRUPTED', 'File is not a valid VSDX archive')

    blocks: List[ExtractedBlock] = []
    with zipfile.ZipFile(file_path, 'r') as zf:
        names = zf.namelist()
        page_titles: Dict[str, str] = {}

        if 'visio/pages/pages.xml' in names:
            try:
                root = ET.fromstring(zf.read('visio/pages/pages.xml'))
                page_counter = 0
                for page_el in root.iter():
                    local_tag = page_el.tag.split('}')[-1]
                    if local_tag == 'Page':
                        page_counter += 1
                        name_attr = page_el.attrib.get('NameU') or page_el.attrib.get('Name')
                        if name_attr:
                            page_titles[f'page{page_counter}.xml'] = name_attr
            except ET.ParseError:
                pass

        page_files = sorted(
            [n for n in names if re.match(r'^visio/pages/page\d+\.xml$', n)],
            key=lambda p: int(re.search(r'page(\d+)\.xml', p).group(1)),
        )

        for idx, page_file in enumerate(page_files, start=1):
            base = os.path.basename(page_file)
            page_name = page_titles.get(base, f'Halaman Visio {idx}')
            texts: List[str] = []
            try:
                p_root = ET.fromstring(zf.read(page_file))
                for el in p_root.iter():
                    if el.tag.endswith('Text'):
                        txt = ''.join(el.itertext()).strip()
                        if txt:
                            texts.append(txt)
            except ET.ParseError:
                continue

            if texts:
                blocks.append(
                    ExtractedBlock(
                        text='\n'.join(texts),
                        block_type='visio',
                        heading=page_name,
                        section_path=page_name,
                        location_type='visio_page',
                        page_start=idx,
                        page_end=idx,
                    )
                )

    warnings = ['Dukungan terbatas: diagram tidak dipahami secara visual']
    if not blocks:
        return ParseResult(blocks=[], extract_status='no_text', warnings=warnings)
    return ParseResult(blocks=blocks, page_count=len(page_files), extract_status='ok', warnings=warnings)


def parse_image(file_path: str, ocr_fn: Optional[Callable[[bytes], str]] = None) -> ParseResult:
    """Optional OCR on PNG/JPG diagrams with limited-support notice."""
    warnings = ['Dukungan terbatas: diagram tidak dipahami secara visual']
    with open(file_path, 'rb') as f:
        img_bytes = f.read()

    ocr_runner = ocr_fn or _run_tesseract_ocr
    try:
        txt = (ocr_runner(img_bytes) or '').strip()
    except Exception as exc:
        warnings.append(f'OCR unavailable: {exc}')
        txt = ''

    if not txt:
        return ParseResult(blocks=[], page_count=1, extract_status='no_text', warnings=warnings)

    return ParseResult(
        blocks=[
            ExtractedBlock(
                text=txt,
                block_type='ocr',
                heading='Gambar / Diagram',
                section_path='Gambar / Diagram',
                location_type='page',
                page_start=1,
                page_end=1,
                is_ocr=True,
            )
        ],
        page_count=1,
        extract_status='ok',
        warnings=warnings,
    )


def parse_document_file(
    file_path: str,
    original_filename: str,
    render_pdf_dest: Optional[str] = None,
    render_pdf_relpath: Optional[str] = None,
    max_pages: int = 300,
    timeout_sec: int = 180,
    ocr_min_chars: int = 40,
) -> ParseResult:
    """Dispatch document extraction by extension."""
    ext = original_filename.rsplit('.', 1)[-1].lower() if '.' in original_filename else ''
    if ext == 'pdf':
        return parse_pdf(file_path, max_pages=max_pages, ocr_min_chars=ocr_min_chars)
    if ext == 'docx':
        return parse_docx(
            file_path,
            render_pdf_dest=render_pdf_dest,
            render_pdf_relpath=render_pdf_relpath,
            max_pages=max_pages,
            timeout_sec=timeout_sec,
        )
    if ext == 'xlsx':
        return parse_xlsx(
            file_path,
            render_pdf_dest=render_pdf_dest,
            render_pdf_relpath=render_pdf_relpath,
            max_pages=max_pages,
            timeout_sec=timeout_sec,
        )
    if ext in {'txt', 'cfg', 'conf', 'yaml', 'yml', 'json', 'log', 'ini'}:
        return parse_text_config(file_path)
    if ext == 'vsdx':
        return parse_vsdx(file_path)
    if ext in {'png', 'jpg', 'jpeg'}:
        return parse_image(file_path)

    raise IngestionParseError('UNSUPPORTED_FORMAT', f'Unsupported format: .{ext}')
