"""
Post-generation validation:
- NO_ANSWER detection
- Citation marker [n] sanitization and enforcement
- Grounding verification for IPv4/CIDR, VLAN IDs, and CLI commands
- Safe HTML neutralization (XSS prevention)
"""
import html
import re
from typing import List, Set, Tuple

_NO_ANSWER_RE = re.compile(r'^\s*NO_ANSWER\b|\bNO_ANSWER\s*$', re.IGNORECASE)
_MARKER_RE = re.compile(r'\[(\d+)\]')
_IP_CIDR_RE = re.compile(r'\b(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?\b')
_VLAN_RE = re.compile(r'\bvlan\s+(\d{1,4})\b', re.IGNORECASE)
_INLINE_CODE_RE = re.compile(r'`([^`\n]{3,80})`')


def is_no_answer(text: str) -> bool:
    """Detect whether the LLM returned the deterministic NO_ANSWER refusal token."""
    cleaned = (text or '').strip()
    if not cleaned:
        return True
    if cleaned.upper() == 'NO_ANSWER':
        return True
    return bool(_NO_ANSWER_RE.match(cleaned)) and len(cleaned) <= 40


def sanitize_markdown_output(text: str) -> str:
    """Escape raw HTML tags while preserving plain markdown formatting and newlines."""
    if not text:
        return ''
    # Neutralize <script>, <img>, <a>, etc. so no raw HTML can execute in browser
    escaped = html.escape(text, quote=False)
    return escaped


def _normalize_citation_variants(text: str) -> str:
    """Normalize [Sumber 1], [Chunk 1, 2], [1, 2] variants into standard [1][2] markers."""
    if not text:
        return ''

    def _expand_multi(match: re.Match) -> str:
        nums = re.findall(r'\d+', match.group(0))
        return ''.join(f'[{n}]' for n in nums) if nums else match.group(0)

    return re.sub(
        r'\[\s*(?:(?:Sumber|Source|Chunk|Dokumen|Doc)\s*)?\d+(?:\s*,\s*(?:(?:Sumber|Source|Chunk|Dokumen|Doc)\s*)?\d+)*\s*\]',
        _expand_multi,
        text,
        flags=re.IGNORECASE,
    )


def strip_invalid_markers(text: str, max_rank: int) -> Tuple[str, List[int]]:
    """Remove [n] markers outside 1..max_rank and return ordered unique valid ranks cited."""
    valid_ranks: List[int] = []
    seen: Set[int] = set()

    def _replace(match: re.Match) -> str:
        num = int(match.group(1))
        if 1 <= num <= max_rank:
            if num not in seen:
                seen.add(num)
                valid_ranks.append(num)
            return f'[{num}]'
        return ''

    normalized = _normalize_citation_variants(text or '')
    cleaned = _MARKER_RE.sub(_replace, normalized)
    # Clean leftover double spaces before punctuation caused by removed markers
    cleaned = re.sub(r'[ \t]{2,}', ' ', cleaned)
    cleaned = re.sub(r'\s+([.,;:])', r'\1', cleaned)
    return cleaned.strip(), valid_ranks


def check_technical_grounding(answer_text: str, cited_chunks_texts: List[str]) -> List[str]:
    """Verify IPs, CIDRs, VLAN IDs, and code commands in answer appear in cited chunks."""
    if not answer_text or not cited_chunks_texts:
        return []

    source_blob = '\n'.join(cited_chunks_texts).lower()
    ungrounded: List[str] = []

    for ip in _IP_CIDR_RE.findall(answer_text):
        # Allow base IP match if source had subnet mask /24 etc.
        ip_base = ip.split('/')[0]
        if ip.lower() not in source_blob and ip_base.lower() not in source_blob:
            ungrounded.append(ip)

    for vlan_id in _VLAN_RE.findall(answer_text):
        if vlan_id not in source_blob:
            ungrounded.append(f'VLAN {vlan_id}')

    for code_snippet in _INLINE_CODE_RE.findall(answer_text):
        snip = code_snippet.strip()
        # Only verify CLI/technical commands containing spaces, slashes, dots, or digits
        if any(ch in snip for ch in (' ', '/', '.', '-')) and len(snip) >= 5:
            if snip.lower() not in source_blob:
                # Check if at least core command tokens appear in source
                tokens = [t.lower() for t in re.findall(r'[A-Za-z0-9._:/-]+', snip) if len(t) >= 2]
                if tokens and not all(tok in source_blob for tok in tokens):
                    ungrounded.append(snip)

    # Deduplicate preserving order
    seen = set()
    unique_ungrounded = []
    for item in ungrounded:
        if item not in seen:
            seen.add(item)
            unique_ungrounded.append(item)
    return unique_ungrounded
