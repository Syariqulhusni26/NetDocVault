"""
End-to-end RAG query orchestration pipeline for NetDocVault AI Assistant.
"""
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from models import (
    db,
    User,
    AIConversation,
    AIMessage,
    AIMessageCitation,
)
from services.audit import log_action, utc_now
from app.ai.config import get_ai_setting, _as_bool, _as_float, _as_int
from app.ai.security import get_ai_accessible_document_ids, get_user_clearance
from app.ai.providers import (
    get_llm_provider,
    get_embedding_provider,
    get_reranker_provider,
    ChatMessage,
    LLMProvider,
    EmbeddingProvider,
    RerankerProvider,
    ProviderError,
    ClassificationViolationError,
)
from app.ai.retrieval.qdrant_store import QdrantStore
from app.ai.retrieval.hybrid import retrieve_hybrid_chunks
from app.ai.citations.builder import build_citation_payload
from app.ai.generation.prompts import (
    detect_question_language,
    build_rag_messages,
    REFUSAL_TEXT,
    NO_ACCESSIBLE_DOCS_TEXT,
    UNAVAILABLE_TEXT,
    UNVERIFIED_WARNING_TEXT,
)
from app.ai.generation.rewriter import rewrite_followup_question
from app.ai.generation.validator import (
    is_no_answer,
    sanitize_markdown_output,
    strip_invalid_markers,
    check_technical_grounding,
)


@dataclass
class QueryResult:
    request_id: str
    conversation_public_id: str
    message_public_id: str
    answer: str
    citations: List[Dict[str, Any]] = field(default_factory=list)
    status: str = 'answered'  # answered | refused | error
    language: str = 'id'
    model: str = ''
    latency_ms: int = 0
    unverified_warning: bool = False
    ungrounded_values: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'request_id': self.request_id,
            'conversation_id': self.conversation_public_id,
            'message_id': self.message_public_id,
            'answer': self.answer,
            'citations': self.citations,
            'status': self.status,
            'language': self.language,
            'model': self.model,
            'latency_ms': self.latency_ms,
            'unverified_warning': self.unverified_warning,
        }


def _persist_turn(
    user: User,
    conversation: Optional[AIConversation],
    question_text: str,
    answer_text: str,
    status: str,
    lang: str,
    model_name: str,
    latency_ms: int,
    request_id: str,
    citations_payloads: List[Dict[str, Any]],
) -> tuple[AIConversation, AIMessage]:
    """Persist user question (respecting privacy policy) + assistant response + citation snapshots."""
    store_query = _as_bool(get_ai_setting('AI_STORE_QUERY_TEXT', True), True)
    stored_q = question_text if store_query else '[Pertanyaan tidak disimpan sesuai kebijakan privasi]'

    if conversation is None:
        title_src = question_text.strip().splitlines()[0][:60] if store_query else 'Percakapan AI'
        conversation = AIConversation(
            public_id=uuid.uuid4().hex,
            user_id=user.id,
            title=title_src or 'Percakapan Baru',
        )
        db.session.add(conversation)
        db.session.flush()
    else:
        conversation.updated_at = utc_now()

    user_msg = AIMessage(
        public_id=uuid.uuid4().hex,
        conversation_id=conversation.id,
        role='user',
        content=stored_q,
        status='answered',
        language=lang,
        request_id=request_id,
    )
    asst_msg = AIMessage(
        public_id=uuid.uuid4().hex,
        conversation_id=conversation.id,
        role='assistant',
        content=answer_text,
        status=status,
        language=lang,
        model=model_name,
        latency_ms=latency_ms,
        request_id=request_id,
    )
    db.session.add(user_msg)
    db.session.add(asst_msg)
    db.session.flush()

    for cit in citations_payloads:
        snap = AIMessageCitation(
            message_id=asst_msg.id,
            chunk_id=cit.get('chunk_id'),
            document_id=cit.get('document_id'),
            version_id=cit.get('version_id'),
            doc_title_snapshot=cit['document_title'],
            version_number_snapshot=cit['version_number'],
            location_label_snapshot=cit['location_label'],
            section_path_snapshot=cit['section_path'],
            rank=cit['rank'],
            score=cit['score'],
        )
        db.session.add(snap)

    db.session.commit()
    return conversation, asst_msg


def run_rag_query(
    user: User,
    question: str,
    conversation: Optional[AIConversation] = None,
    scope_category_id: Optional[int] = None,
    scope_document_id: Optional[int] = None,
    fallback_lang: str = 'id',
    ip_address: str = '',
    llm_provider: Optional[LLMProvider] = None,
    embedding_provider: Optional[EmbeddingProvider] = None,
    qdrant_store: Optional[QdrantStore] = None,
    reranker_provider: Optional[RerankerProvider] = None,
) -> QueryResult:
    """Execute full RBAC-enforced RAG pipeline with deterministic refusal & grounding validation."""
    t0 = time.monotonic()
    request_id = uuid.uuid4().hex[:16]
    lang = detect_question_language(question, fallback_lang=fallback_lang)

    llm = llm_provider or get_llm_provider()
    embedder = embedding_provider or get_embedding_provider()
    qdrant = qdrant_store or QdrantStore(
        url=get_ai_setting('QDRANT_URL', 'http://qdrant:6333'),
        collection_name=get_ai_setting('QDRANT_COLLECTION', 'netdocvault_chunks'),
    )
    reranker = reranker_provider or get_reranker_provider()
    model_name = getattr(llm, 'llm_model', getattr(llm, 'model', ''))

    # Step 1: Follow-up rewrite (max 4 turns, skip if standalone)
    effective_query = question
    if conversation is not None:
        recent_rows = (
            conversation.messages.order_by(AIMessage.created_at.desc())
            .limit(8)
            .all()
        )
        recent_msgs = [ChatMessage(role=m.role, content=m.content) for m in reversed(recent_rows)]
        effective_query = rewrite_followup_question(question, recent_msgs, llm)

    # Step 2: Single source of truth RBAC + clearance + scope
    allowed_ids = get_ai_accessible_document_ids(
        user,
        category_id=scope_category_id,
        document_id=scope_document_id,
    )
    if not allowed_ids:
        latency_ms = int((time.monotonic() - t0) * 1000)
        refusal = NO_ACCESSIBLE_DOCS_TEXT[lang]
        conv, msg = _persist_turn(
            user, conversation, question, refusal, 'refused', lang, model_name, latency_ms, request_id, []
        )
        log_action(
            user.id,
            'ai.refused',
            detail=f'req={request_id} conv={conv.public_id} reason=no_accessible_docs',
            ip_address=ip_address,
        )
        return QueryResult(
            request_id=request_id,
            conversation_public_id=conv.public_id,
            message_public_id=msg.public_id,
            answer=refusal,
            citations=[],
            status='refused',
            language=lang,
            model=model_name,
            latency_ms=latency_ms,
        )

    # Step 3: Hybrid retrieval + SQL re-verification
    try:
        retrieved, top_score = retrieve_hybrid_chunks(
            query=effective_query,
            allowed_doc_ids=allowed_ids,
            user_clearance=get_user_clearance(user),
            embedding_provider=embedder,
            qdrant_store=qdrant,
            reranker_provider=reranker,
        )
    except ProviderError as exc:
        latency_ms = int((time.monotonic() - t0) * 1000)
        err_msg = UNAVAILABLE_TEXT[lang]
        conv, msg = _persist_turn(
            user, conversation, question, err_msg, 'error', lang, model_name, latency_ms, request_id, []
        )
        log_action(
            user.id,
            'ai.error',
            detail=f'req={request_id} conv={conv.public_id} stage=retrieval err={type(exc).__name__}',
            ip_address=ip_address,
        )
        return QueryResult(
            request_id=request_id,
            conversation_public_id=conv.public_id,
            message_public_id=msg.public_id,
            answer=err_msg,
            citations=[],
            status='error',
            language=lang,
            model=model_name,
            latency_ms=latency_ms,
        )

    # Step 4: Deterministic relevance gate (no LLM call when below threshold)
    threshold = _as_float(get_ai_setting('AI_RELEVANCE_THRESHOLD', 0.35), 0.35)
    if not retrieved or top_score < threshold:
        latency_ms = int((time.monotonic() - t0) * 1000)
        refusal = REFUSAL_TEXT[lang]
        conv, msg = _persist_turn(
            user, conversation, question, refusal, 'refused', lang, model_name, latency_ms, request_id, []
        )
        log_action(
            user.id,
            'ai.refused',
            detail=f'req={request_id} conv={conv.public_id} top_score={top_score:.3f} threshold={threshold:.3f}',
            ip_address=ip_address,
        )
        return QueryResult(
            request_id=request_id,
            conversation_public_id=conv.public_id,
            message_public_id=msg.public_id,
            answer=refusal,
            citations=[],
            status='refused',
            language=lang,
            model=model_name,
            latency_ms=latency_ms,
        )

    # Step 5: Enforce Cloud Provider classification guard BEFORE LLM prompt
    if getattr(llm, 'is_cloud', False):
        from app.ai.providers.openai_compat import ensure_cloud_classification_allowed
        try:
            ensure_cloud_classification_allowed([item.document.classification for item in retrieved])
        except ClassificationViolationError:
            latency_ms = int((time.monotonic() - t0) * 1000)
            err_msg = UNAVAILABLE_TEXT[lang]
            conv, msg = _persist_turn(
                user, conversation, question, err_msg, 'error', lang, model_name, latency_ms, request_id, []
            )
            log_action(
                user.id,
                'ai.error',
                detail=f'req={request_id} conv={conv.public_id} blocked=cloud_classification_guard',
                ip_address=ip_address,
            )
            return QueryResult(
                request_id=request_id,
                conversation_public_id=conv.public_id,
                message_public_id=msg.public_id,
                answer=err_msg,
                citations=[],
                status='error',
                language=lang,
                model=model_name,
                latency_ms=latency_ms,
            )

    # Step 6: Generate answer with strict prompt & post-generation validation
    temperature = _as_float(get_ai_setting('AI_LLM_TEMPERATURE', 0.1), 0.1)
    max_tokens = _as_int(get_ai_setting('AI_LLM_MAX_TOKENS', 1024), 1024)
    timeout = _as_float(get_ai_setting('AI_LLM_TIMEOUT', 90.0), 90.0)

    def _call_llm(extra_instr: Optional[str] = None) -> str:
        msgs = build_rag_messages(question, retrieved, lang=lang, extra_instruction=extra_instr)
        kwargs: Dict[str, Any] = {'temperature': temperature, 'max_tokens': max_tokens, 'timeout': timeout}
        if getattr(llm, 'is_cloud', False):
            kwargs['source_classifications'] = [item.document.classification for item in retrieved]
        resp = llm.chat(msgs, **kwargs)
        return resp.text

    try:
        raw_answer = _call_llm()
    except ProviderError as exc:
        latency_ms = int((time.monotonic() - t0) * 1000)
        err_msg = UNAVAILABLE_TEXT[lang]
        conv, msg = _persist_turn(
            user, conversation, question, err_msg, 'error', lang, model_name, latency_ms, request_id, []
        )
        log_action(
            user.id,
            'ai.error',
            detail=f'req={request_id} conv={conv.public_id} stage=generation err={type(exc).__name__}',
            ip_address=ip_address,
        )
        return QueryResult(
            request_id=request_id,
            conversation_public_id=conv.public_id,
            message_public_id=msg.public_id,
            answer=err_msg,
            citations=[],
            status='error',
            language=lang,
            model=model_name,
            latency_ms=latency_ms,
        )

    if is_no_answer(raw_answer):
        latency_ms = int((time.monotonic() - t0) * 1000)
        refusal = REFUSAL_TEXT[lang]
        conv, msg = _persist_turn(
            user, conversation, question, refusal, 'refused', lang, model_name, latency_ms, request_id, []
        )
        log_action(
            user.id,
            'ai.refused',
            detail=f'req={request_id} conv={conv.public_id} reason=llm_no_answer',
            ip_address=ip_address,
        )
        return QueryResult(
            request_id=request_id,
            conversation_public_id=conv.public_id,
            message_public_id=msg.public_id,
            answer=refusal,
            citations=[],
            status='refused',
            language=lang,
            model=model_name,
            latency_ms=latency_ms,
        )

    clean_answer, cited_ranks = strip_invalid_markers(raw_answer, len(retrieved))

    # Regenerate ONCE if no valid citation markers were included
    if not cited_ranks:
        try:
            regen_answer = _call_llm(
                extra_instr='Anda WAJIB menyertakan penanda sitasi [1], [2], dst. setelah setiap fakta sesuai nomor chunk konteks, atau balas NO_ANSWER jika tidak ada di konteks.'
            )
            if is_no_answer(regen_answer):
                cited_ranks = []
            else:
                clean_answer, cited_ranks = strip_invalid_markers(regen_answer, len(retrieved))
        except ProviderError:
            cited_ranks = []

    if not cited_ranks:
        latency_ms = int((time.monotonic() - t0) * 1000)
        refusal = REFUSAL_TEXT[lang]
        conv, msg = _persist_turn(
            user, conversation, question, refusal, 'refused', lang, model_name, latency_ms, request_id, []
        )
        log_action(
            user.id,
            'ai.refused',
            detail=f'req={request_id} conv={conv.public_id} reason=no_valid_citations',
            ip_address=ip_address,
        )
        return QueryResult(
            request_id=request_id,
            conversation_public_id=conv.public_id,
            message_public_id=msg.public_id,
            answer=refusal,
            citations=[],
            status='refused',
            language=lang,
            model=model_name,
            latency_ms=latency_ms,
        )

    # Grounding check on technical values (IP, CIDR, VLAN, CLI commands)
    cited_texts = [retrieved[r - 1].chunk.text for r in cited_ranks]
    ungrounded = check_technical_grounding(clean_answer, cited_texts)
    if ungrounded:
        try:
            regen2 = _call_llm(
                extra_instr=(
                    'Perhatian: Pastikan semua IP, CIDR, nomor VLAN, dan perintah CLI disalin PERSIS '
                    'dari chunk yang dikutip. Jangan mengarang nilai baru.'
                )
            )
            if not is_no_answer(regen2):
                cand_answer, cand_ranks = strip_invalid_markers(regen2, len(retrieved))
                if cand_ranks:
                    cand_texts = [retrieved[r - 1].chunk.text for r in cand_ranks]
                    cand_ungrounded = check_technical_grounding(cand_answer, cand_texts)
                    if len(cand_ungrounded) <= len(ungrounded):
                        clean_answer = cand_answer
                        cited_ranks = cand_ranks
                        ungrounded = cand_ungrounded
        except ProviderError:
            pass

    unverified_warning = bool(ungrounded)
    safe_answer = sanitize_markdown_output(clean_answer)
    if unverified_warning:
        safe_answer = f"{safe_answer}\n\n> ⚠️ {UNVERIFIED_WARNING_TEXT[lang]}"

    # Step 7: Remap cited markers [old_rank] -> compact [1..k] and build server-side citations
    rank_remap: Dict[int, int] = {old_r: new_r for new_r, old_r in enumerate(cited_ranks, start=1)}

    def _remap_markers(text: str) -> str:
        import re
        return re.sub(r'\[(\d+)\]', lambda m: f"[{rank_remap.get(int(m.group(1)), m.group(1))}]", text)

    safe_answer = _remap_markers(safe_answer)

    citations_payloads: List[Dict[str, Any]] = []
    cited_doc_ids: List[int] = []
    for old_r in cited_ranks:
        new_r = rank_remap[old_r]
        item = retrieved[old_r - 1]
        citations_payloads.append(
            build_citation_payload(
                rank=new_r,
                chunk=item.chunk,
                doc=item.document,
                ver=item.version,
                score=item.score,
                lang=lang,
            )
        )
        if item.document.id not in cited_doc_ids:
            cited_doc_ids.append(item.document.id)

    latency_ms = int((time.monotonic() - t0) * 1000)
    conv, msg = _persist_turn(
        user, conversation, question, safe_answer, 'answered', lang, model_name, latency_ms, request_id, citations_payloads
    )

    log_action(
        user.id,
        'ai.query',
        document_id=cited_doc_ids[0] if cited_doc_ids else None,
        detail=f'req={request_id} conv={conv.public_id} cited_docs={cited_doc_ids} status=answered',
        ip_address=ip_address,
    )

    return QueryResult(
        request_id=request_id,
        conversation_public_id=conv.public_id,
        message_public_id=msg.public_id,
        answer=safe_answer,
        citations=citations_payloads,
        status='answered',
        language=lang,
        model=model_name,
        latency_ms=latency_ms,
        unverified_warning=unverified_warning,
        ungrounded_values=ungrounded,
    )
