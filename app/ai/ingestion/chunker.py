"""
Structure-aware chunker for NetDocVault AI ingestion pipeline.
- Respects chapter boundaries (never merges across different section_path)
- Targets 350-500 tokens with ~50-token intra-chapter overlap
- Keeps tables intact or splits cleanly between complete rows with repeated header
- Keeps network config blocks intact when <= max_tokens
- Applies secret masking BEFORE returning chunks for storage/embedding
"""
import hashlib
import re
from dataclasses import dataclass
from typing import List, Optional

from app.ai.ingestion.parsers import ExtractedBlock
from app.ai.security import mask_secrets


@dataclass
class ChunkItem:
    chunk_index: int
    text: str
    text_hash: str
    location_type: str
    page_start: Optional[int]
    page_end: Optional[int]
    line_start: Optional[int]
    line_end: Optional[int]
    sheet_name: Optional[str]
    section_path: str
    heading: str
    is_ocr: bool
    token_count: int


def estimate_tokens(text: str) -> int:
    """Deterministic token estimator accounting for both words and BPE char density."""
    if not text:
        return 0
    words = re.findall(r'\S+', text)
    word_est = len(words) * 1.3
    char_est = len(text) / 3.0
    return max(1, int(round(max(word_est, char_est))))


def _tail_overlap_text(text: str, overlap_tokens: int) -> str:
    if overlap_tokens <= 0 or not text:
        return ''
    target_words = max(1, int(overlap_tokens / 1.3))
    words = text.split()
    if len(words) <= target_words:
        return text
    return ' '.join(words[-target_words:])


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def build_embedding_input(doc_title: str, version_number: int, chunk: ChunkItem) -> str:
    """Build contextualized string passed to EmbeddingProvider (metadata not shown in UI snippet)."""
    return (
        f"[Dokumen: {doc_title} | Versi: v{version_number} | Bagian: {chunk.section_path}]\n"
        f"{chunk.text}"
    )


def _split_large_table(block: ExtractedBlock, max_tokens: int) -> List[ExtractedBlock]:
    """Split oversized table strictly between rows, repeating header on every piece."""
    rows = block.table_rows or block.text.splitlines()
    header_line = f'[Tabel: {block.table_header}]' if block.table_header else ''
    pieces: List[ExtractedBlock] = []
    cur_rows: List[str] = []

    for row in rows:
        candidate = ([header_line] if header_line else []) + cur_rows + [row]
        if cur_rows and estimate_tokens('\n'.join(candidate)) > max_tokens:
            pieces.append(
                ExtractedBlock(
                    text='\n'.join(([header_line] if header_line else []) + cur_rows),
                    block_type='table',
                    heading=block.heading,
                    section_path=block.section_path,
                    location_type=block.location_type,
                    page_start=block.page_start,
                    page_end=block.page_end,
                    line_start=block.line_start,
                    line_end=block.line_end,
                    sheet_name=block.sheet_name,
                    is_ocr=block.is_ocr,
                )
            )
            cur_rows = [row]
        else:
            cur_rows.append(row)

    if cur_rows:
        pieces.append(
            ExtractedBlock(
                text='\n'.join(([header_line] if header_line else []) + cur_rows),
                block_type='table',
                heading=block.heading,
                section_path=block.section_path,
                location_type=block.location_type,
                page_start=block.page_start,
                page_end=block.page_end,
                line_start=block.line_start,
                line_end=block.line_end,
                sheet_name=block.sheet_name,
                is_ocr=block.is_ocr,
            )
        )
    return pieces


def _split_long_lines_block(block: ExtractedBlock, target_tokens: int, max_tokens: int, overlap_tokens: int) -> List[ExtractedBlock]:
    """Split oversized text/config block by line boundaries preserving line numbers when available."""
    lines = block.text.splitlines()
    pieces: List[ExtractedBlock] = []
    cur: List[str] = []
    start_offset = 0
    base_line = block.line_start or 1

    for idx, line in enumerate(lines):
        candidate = '\n'.join(cur + [line])
        if cur and estimate_tokens(candidate) > max_tokens:
            chunk_text = '\n'.join(cur)
            pieces.append(
                ExtractedBlock(
                    text=chunk_text,
                    block_type=block.block_type,
                    heading=block.heading,
                    section_path=block.section_path,
                    location_type=block.location_type,
                    page_start=block.page_start,
                    page_end=block.page_end,
                    line_start=(base_line + start_offset) if block.line_start else None,
                    line_end=(base_line + idx - 1) if block.line_start else None,
                    sheet_name=block.sheet_name,
                    is_ocr=block.is_ocr,
                )
            )
            # Small intra-section line overlap only for paragraphs, not config blocks
            if block.block_type != 'config' and overlap_tokens > 0:
                tail_lines = cur[-2:] if len(cur) >= 2 else cur[-1:]
                cur = list(tail_lines) + [line]
                start_offset = max(0, idx - len(tail_lines))
            else:
                cur = [line]
                start_offset = idx
        else:
            cur.append(line)

    if cur:
        pieces.append(
            ExtractedBlock(
                text='\n'.join(cur),
                block_type=block.block_type,
                heading=block.heading,
                section_path=block.section_path,
                location_type=block.location_type,
                page_start=block.page_start,
                page_end=block.page_end,
                line_start=(base_line + start_offset) if block.line_start else None,
                line_end=(base_line + len(lines) - 1) if block.line_start else None,
                sheet_name=block.sheet_name,
                is_ocr=block.is_ocr,
            )
        )
    return pieces


def chunk_blocks(
    blocks: List[ExtractedBlock],
    target_tokens: int = 420,
    max_tokens: int = 500,
    overlap_tokens: int = 50,
    extra_secret_patterns: Optional[List[str]] = None,
) -> List[ChunkItem]:
    """Group and split ExtractedBlocks into structure-respecting, secret-masked ChunkItems."""
    if not blocks:
        return []

    # Step 1: Pre-split any individual oversized block (table / config / long page)
    normalized: List[ExtractedBlock] = []
    for blk in blocks:
        if not blk.text or not blk.text.strip():
            continue
        tok = estimate_tokens(blk.text)
        if tok <= max_tokens:
            normalized.append(blk)
        elif blk.block_type == 'table':
            normalized.extend(_split_large_table(blk, max_tokens=max_tokens))
        else:
            normalized.extend(_split_long_lines_block(blk, target_tokens, max_tokens, overlap_tokens))

    # Step 2: Merge small adjacent blocks ONLY within the same section_path & location_type & compatible block_type
    chunks: List[ChunkItem] = []
    cur_group: List[ExtractedBlock] = []

    def emit_group(group: List[ExtractedBlock], carry_overlap: str = '') -> str:
        if not group:
            return ''
        sep = '\n' if group[0].block_type == 'config' else '\n\n'
        raw_body = sep.join(b.text.strip() for b in group if b.text.strip())
        if carry_overlap and group[0].block_type not in ('table', 'config'):
            combined = f'{carry_overlap}\n\n{raw_body}'
        else:
            combined = raw_body

        masked = mask_secrets(combined, extra_patterns=extra_secret_patterns).strip()
        if not masked:
            return ''

        pages = [p for b in group for p in (b.page_start, b.page_end) if p is not None]
        lines = [ln for b in group for ln in (b.line_start, b.line_end) if ln is not None]
        first = group[0]
        last = group[-1]
        if len(group) > 1 and first.section_path != last.section_path:
            if first.block_type == 'config':
                sec_path = f'{first.heading} .. {last.heading}'[:240]
            else:
                sec_path = f'{first.heading} {last.heading}'.strip()[:240]
        else:
            sec_path = first.section_path
        chunks.append(
            ChunkItem(
                chunk_index=len(chunks),
                text=masked,
                text_hash=_sha256_text(masked),
                location_type=first.location_type,
                page_start=min(pages) if pages else None,
                page_end=max(pages) if pages else None,
                line_start=min(lines) if lines else None,
                line_end=max(lines) if lines else None,
                sheet_name=first.sheet_name,
                section_path=sec_path,
                heading=first.heading,
                is_ocr=any(b.is_ocr for b in group),
                token_count=estimate_tokens(masked),
            )
        )
        return _tail_overlap_text(raw_body, overlap_tokens)

    prev_section_path: Optional[str] = None
    overlap_buf = ''

    for blk in normalized:
        if not cur_group:
            cur_group.append(blk)
            continue

        same_section = (blk.section_path == cur_group[-1].section_path)
        same_loc = (blk.location_type == cur_group[-1].location_type and blk.sheet_name == cur_group[-1].sheet_name)
        cur_family = (cur_group[-1].heading or '').strip().lower().split()[:1]
        blk_family = (blk.heading or '').strip().lower().split()[:1]
        both_line_config = (
            blk.block_type == 'config'
            and cur_group[-1].block_type == 'config'
            and same_loc
            and blk.location_type == 'line_range'
            and cur_family == blk_family
            and bool(cur_family)
        )
        is_atomic_special = blk.block_type == 'table' or cur_group[-1].block_type == 'table' or (
            (blk.block_type == 'config' or cur_group[-1].block_type == 'config') and not both_line_config
        )
        # Merge standalone short chapter/heading banner (<=15 tokens) into its immediately following body block
        orphan_heading_merge = (
            len(cur_group) == 1
            and cur_group[0].block_type == 'paragraph'
            and blk.block_type == 'paragraph'
            and same_loc
            and estimate_tokens(cur_group[0].text) <= 15
            and (
                cur_group[0].page_end is None
                or blk.page_start is None
                or abs(blk.page_start - cur_group[0].page_end) <= 1
            )
        )

        join_sep = '\n' if both_line_config else '\n\n'
        cur_text = join_sep.join(b.text for b in cur_group)
        combined_tokens = estimate_tokens(cur_text + join_sep + blk.text)

        # Merge compatible adjacent blocks within chapter (or consecutive line-range config stanzas)
        if (same_section or both_line_config or orphan_heading_merge) and same_loc and not is_atomic_special and combined_tokens <= target_tokens:
            cur_group.append(blk)
        else:
            last_sec = cur_group[0].section_path
            carry = overlap_buf if (prev_section_path == last_sec) else ''
            overlap_buf = emit_group(cur_group, carry_overlap=carry)
            prev_section_path = last_sec
            cur_group = [blk]

    if cur_group:
        last_sec = cur_group[0].section_path
        carry = overlap_buf if (prev_section_path == last_sec) else ''
        emit_group(cur_group, carry_overlap=carry)

    return chunks
