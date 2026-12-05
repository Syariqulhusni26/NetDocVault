"""
Follow-up question rewriter (uses at most last 4 conversation turns, only when needed).
"""
import re
from typing import List
from app.ai.providers.base import ChatMessage, LLMProvider, ProviderError

_FOLLOWUP_MARKERS = re.compile(
    r'\b(itu|tersebut|nya|tadi|sebelumnya|lanjut|bagaimana dengan|lalu|selanjutnya|yang sama|'
    r'it|that|this|they|them|those|these|what about|how about|same|previous|next step)\b',
    re.IGNORECASE,
)

_EXPLICIT_TARGET_RE = re.compile(
    r'\b(dokumen|document|file|sw-[a-z0-9_-]+|runbook|skripsi|sop)\b',
    re.IGNORECASE,
)

_STRONG_ANAPHOR_RE = re.compile(
    r'\b(itu|tersebut|tadi|sebelumnya|yang sama|it|that|this|they|them|those|these|previous)\b',
    re.IGNORECASE,
)


def is_standalone_question(question: str, has_history: bool) -> bool:
    """Return True if the question is already standalone and does not require rewriting."""
    if not has_history:
        return True
    q = (question or '').strip()
    if not q:
        return True
    if len(q.split()) >= 6 and _EXPLICIT_TARGET_RE.search(q) and not _STRONG_ANAPHOR_RE.search(q):
        return True
    if _FOLLOWUP_MARKERS.search(q):
        return False
    # Very short questions (< 5 words) in an active conversation may rely on prior context
    if len(q.split()) <= 4:
        return False
    return True


def rewrite_followup_question(
    question: str,
    recent_turns: List[ChatMessage],
    llm_provider: LLMProvider,
) -> str:
    """Rewrite follow-up question into standalone search query using <= 4 recent turns."""
    trimmed_history = recent_turns[-8:]  # 4 turns = up to 8 messages (user+assistant)
    if is_standalone_question(question, has_history=bool(trimmed_history)):
        return question

    history_text = '\n'.join(f'{m.role.upper()}: {m.content[:300]}' for m in trimmed_history)
    messages = [
        ChatMessage(
            role='system',
            content=(
                "Tulis ulang pertanyaan lanjutan pengguna menjadi satu pertanyaan pencarian mandiri yang lengkap "
                "berdasarkan riwayat percakapan terakhir. Pertahankan istilah teknis (IP, VLAN, perangkat, perintah). "
                "Balas HANYA dengan kalimat pertanyaan mandiri, tanpa penjelasan."
            ),
        ),
        ChatMessage(
            role='user',
            content=f"Riwayat:\n{history_text}\n\nPertanyaan terbaru:\n{question}",
        ),
    ]
    try:
        resp = llm_provider.chat(messages, temperature=0.0, max_tokens=160, timeout=15.0)
        rewritten = (resp.text or '').strip().splitlines()[0].strip()
        return rewritten if len(rewritten) >= 4 else question
    except (ProviderError, Exception):
        return question
