"""
Blueprint `ai` for NetDocVault AI Document Assistant (RAG).
Provides chat UI, RAG query/streaming API, conversation history (IDOR-safe),
feedback recording, health diagnostics, and Admin AI management.
"""
import json
import re
from datetime import timedelta
from flask import Blueprint, render_template, jsonify, request, flash, redirect, url_for, abort, Response, stream_with_context
from flask_login import login_required, current_user
from flask_babel import gettext as _

from app import limiter
from models import db, Document, DocumentVersion, Category, DocChunk, IngestionJob, AISetting, AIConversation, AIMessage, AIFeedback
from services.permissions import permission_required
from services.audit import log_action, utc_now
from services.i18n import get_current_lang
from app.ai.config import get_ai_setting, _as_bool, _as_float, _as_int
from app.ai.security import get_ai_accessible_document_ids
from app.ai.providers import get_llm_provider, get_embedding_provider, get_reranker_provider
from app.ai.retrieval.qdrant_store import QdrantStore
from app.ai.citations.builder import serialize_snapshot_citation
from app.ai.generation.prompts import detect_question_language, UNAVAILABLE_TEXT
from app.ai.generation.pipeline import run_rag_query

ai_bp = Blueprint('ai', __name__, url_prefix='/ai')


def _ai_rate_limit_value() -> str:
    return str(get_ai_setting('AI_RATE_LIMIT', '20 per minute'))


def _ai_user_key() -> str:
    if current_user and getattr(current_user, 'is_authenticated', False):
        return f'ai_user:{current_user.id}'
    return f'ai_ip:{request.remote_addr}'


def collect_ai_service_status():
    """Safely probe all AI dependencies without raising exceptions."""
    ai_enabled = _as_bool(get_ai_setting('AI_ENABLED', False), False)
    ollama_url = get_ai_setting('OLLAMA_BASE_URL', 'http://ollama:11434')
    qdrant_url = get_ai_setting('QDRANT_URL', 'http://qdrant:6333')
    qdrant_collection = get_ai_setting('QDRANT_COLLECTION', 'netdocvault_chunks')

    if not ai_enabled:
        ollama_health = {'name': 'ollama', 'healthy': False, 'status': 'disabled', 'detail': _('AI_ENABLED bernilai false'), 'models': [], 'latency_ms': None}
        qdrant_health = {'name': 'qdrant', 'healthy': False, 'status': 'disabled', 'detail': _('AI_ENABLED bernilai false'), 'latency_ms': None}
        reranker_health = {'name': 'reranker', 'healthy': False, 'status': 'disabled', 'detail': _('AI_ENABLED bernilai false'), 'latency_ms': None}
    else:
        llm = get_llm_provider()
        embed = get_embedding_provider()
        reranker = get_reranker_provider()
        qdrant = QdrantStore(url=qdrant_url, collection_name=qdrant_collection)

        o_res = embed.healthcheck()
        q_res = qdrant.healthcheck()
        r_res = reranker.healthcheck()
        ollama_health = {
            'name': o_res.name, 'healthy': o_res.healthy, 'status': o_res.status,
            'detail': o_res.detail, 'models': o_res.models, 'latency_ms': o_res.latency_ms,
        }
        qdrant_health = {
            'name': q_res.name, 'healthy': q_res.healthy, 'status': q_res.status,
            'detail': q_res.detail, 'latency_ms': q_res.latency_ms,
        }
        reranker_health = {
            'name': r_res.name, 'healthy': r_res.healthy, 'status': r_res.status,
            'detail': r_res.detail, 'latency_ms': r_res.latency_ms,
        }
        if llm.is_cloud:
            c_res = llm.healthcheck()
            ollama_health['cloud_provider'] = {
                'name': c_res.name, 'healthy': c_res.healthy, 'status': c_res.status, 'detail': c_res.detail
            }

    job_counts = {
        'queued': IngestionJob.query.filter_by(status='queued').count(),
        'processing': IngestionJob.query.filter_by(status='processing').count(),
        'indexed': IngestionJob.query.filter_by(status='indexed').count(),
        'failed': IngestionJob.query.filter_by(status='failed').count(),
        'no_text': IngestionJob.query.filter_by(status='no_text').count(),
        'skipped': IngestionJob.query.filter_by(status='skipped').count(),
    }
    total_active_docs = Document.query.filter_by(is_deleted=False).count()
    indexed_docs = (
        db.session.query(DocChunk.document_id)
        .filter(DocChunk.is_active.is_(True))
        .distinct()
        .count()
    )
    active_chunks = DocChunk.query.filter_by(is_active=True).count()

    total_asst_msgs = AIMessage.query.filter_by(role='assistant').count()
    refused_msgs = AIMessage.query.filter_by(role='assistant', status='refused').count()
    seven_days_ago = utc_now() - timedelta(days=7)
    queries_7d = AIMessage.query.filter(
        AIMessage.role == 'user',
        AIMessage.created_at >= seven_days_ago,
    ).count()
    refusal_rate = round((refused_msgs / total_asst_msgs) * 100, 1) if total_asst_msgs > 0 else 0.0

    return {
        'ai_enabled': ai_enabled,
        'ollama_url': ollama_url,
        'qdrant_url': qdrant_url,
        'qdrant_collection': qdrant_collection,
        'embedding_model': get_ai_setting('AI_EMBEDDING_MODEL', 'bge-m3'),
        'llm_model': get_ai_setting('AI_LLM_MODEL', 'qwen2.5:7b-instruct'),
        'reranker_enabled': _as_bool(get_ai_setting('AI_RERANKER_ENABLED', False), False),
        'reranker_model': get_ai_setting('AI_RERANKER_MODEL', 'bge-reranker-v2-m3'),
        'cloud_enabled': _as_bool(get_ai_setting('AI_CLOUD_PROVIDER_ENABLED', False), False),
        'relevance_threshold': _as_float(get_ai_setting('AI_RELEVANCE_THRESHOLD', 0.35), 0.35),
        'store_query_text': _as_bool(get_ai_setting('AI_STORE_QUERY_TEXT', True), True),
        'retention_days': int(get_ai_setting('AI_QUERY_LOG_RETENTION_DAYS', 90)),
        'services': {
            'ollama': ollama_health,
            'qdrant': qdrant_health,
            'reranker': reranker_health,
        },
        'stats': {
            'total_active_docs': total_active_docs,
            'indexed_docs': indexed_docs,
            'active_chunks': active_chunks,
            'jobs': job_counts,
            'conversations': AIConversation.query.count(),
            'messages': total_asst_msgs,
            'refused_messages': refused_msgs,
            'refusal_rate': refusal_rate,
            'queries_7d': queries_7d,
            'queries_per_day': round(queries_7d / 7.0, 1),
            'negative_feedback': AIFeedback.query.filter_by(rating='down').count(),
        },
    }


def purge_expired_ai_history(retention_days: int) -> int:
    """Delete AI conversations older than retention_days."""
    cutoff = utc_now() - timedelta(days=max(1, retention_days))
    old_convs = AIConversation.query.filter(AIConversation.updated_at < cutoff).all()
    count = len(old_convs)
    for conv in old_convs:
        db.session.delete(conv)
    if count:
        db.session.commit()
    return count


@ai_bp.route('/')
@login_required
@permission_required('ai.gunakan')
def chat_page():
    """AI Assistant chat page with scope filter lists strictly filtered by user RBAC & clearance."""
    status_info = collect_ai_service_status()
    allowed_ids = get_ai_accessible_document_ids(current_user)
    accessible_docs = []
    accessible_categories = []
    if allowed_ids:
        accessible_docs = (
            Document.query.filter(Document.id.in_(allowed_ids))
            .order_by(Document.title.asc())
            .all()
        )
        cat_ids = sorted({d.category_id for d in accessible_docs})
        if cat_ids:
            accessible_categories = (
                Category.query.filter(Category.id.in_(cat_ids))
                .order_by(Category.name.asc())
                .all()
            )
    return render_template(
        'ai/chat.html',
        ai_status=status_info,
        accessible_docs=accessible_docs,
        accessible_categories=accessible_categories,
    )


@ai_bp.route('/health')
@login_required
@permission_required('ai.gunakan')
def ai_health():
    """JSON health endpoint for AI subsystem."""
    status_info = collect_ai_service_status()
    return jsonify({
        'status': 'ok' if status_info['ai_enabled'] else 'disabled',
        'ai_enabled': status_info['ai_enabled'],
        'services': status_info['services'],
    })


@ai_bp.route('/api/query', methods=['POST'])
@login_required
@permission_required('ai.gunakan')
@limiter.limit(_ai_rate_limit_value, key_func=_ai_user_key)
def api_query():
    """Execute RAG query and return JSON (or SSE stream when requested)."""
    payload = request.get_json(silent=True) or {}
    question = (payload.get('question') or '').strip()
    ui_lang = get_current_lang()
    q_lang = detect_question_language(question, fallback_lang=ui_lang)

    if not _as_bool(get_ai_setting('AI_ENABLED', False), False):
        return jsonify({
            'status': 'error',
            'answer': UNAVAILABLE_TEXT[q_lang],
            'citations': [],
            'language': q_lang,
            'request_id': '',
        }), 503

    max_chars = _as_int(get_ai_setting('AI_MAX_QUESTION_CHARS', 1000), 1000)
    if not question:
        return jsonify({'status': 'error', 'error': _('Pertanyaan wajib diisi.')}), 400
    if len(question) > max_chars:
        return jsonify({
            'status': 'error',
            'error': _('Panjang pertanyaan melebihi batas %(max)d karakter.', max=max_chars),
        }), 400

    conv_pid = (payload.get('conversation_id') or '').strip()
    conversation = None
    if conv_pid:
        conversation = AIConversation.query.filter_by(public_id=conv_pid, user_id=current_user.id).first()
        if not conversation:
            abort(404)

    scope_category_id = None
    raw_cat = payload.get('category_id')
    if raw_cat not in (None, ''):
        try:
            scope_category_id = int(raw_cat)
        except (TypeError, ValueError):
            scope_category_id = None

    scope_document_id = None
    raw_doc = (payload.get('document_id') or '').strip() if isinstance(payload.get('document_id'), str) else payload.get('document_id')
    if raw_doc:
        if isinstance(raw_doc, int) or (isinstance(raw_doc, str) and raw_doc.isdigit()):
            scope_document_id = int(raw_doc)
        else:
            doc_obj = Document.query.filter_by(public_id=str(raw_doc)).first()
            if not doc_obj:
                abort(404)
            scope_document_id = doc_obj.id

    result = run_rag_query(
        user=current_user,
        question=question,
        conversation=conversation,
        scope_category_id=scope_category_id,
        scope_document_id=scope_document_id,
        fallback_lang=ui_lang,
        ip_address=request.remote_addr or '',
    )

    wants_stream = bool(payload.get('stream')) or ('text/event-stream' in (request.headers.get('Accept') or ''))
    if wants_stream:
        res_dict = result.to_dict()

        def _sse_gen():
            yield f"event: meta\ndata: {json.dumps({'request_id': res_dict['request_id'], 'conversation_id': res_dict['conversation_id']})}\n\n"
            yield f"event: chunk\ndata: {json.dumps({'delta': res_dict['answer']})}\n\n"
            yield f"event: done\ndata: {json.dumps(res_dict)}\n\n"

        return Response(stream_with_context(_sse_gen()), mimetype='text/event-stream')

    return jsonify(result.to_dict())


@ai_bp.route('/api/conversations', methods=['GET'])
@login_required
@permission_required('ai.lihat_riwayat_sendiri')
def api_list_conversations():
    """List only the authenticated user's AI conversations."""
    convs = (
        AIConversation.query.filter_by(user_id=current_user.id)
        .order_by(AIConversation.updated_at.desc())
        .limit(50)
        .all()
    )
    return jsonify({
        'status': 'success',
        'conversations': [
            {
                'id': c.public_id,
                'title': c.title,
                'created_at': c.created_at.isoformat() if c.created_at else None,
                'updated_at': c.updated_at.isoformat() if c.updated_at else None,
            }
            for c in convs
        ],
    })


@ai_bp.route('/api/conversations/<conv_public_id>', methods=['GET'])
@login_required
@permission_required('ai.lihat_riwayat_sendiri')
def api_get_conversation(conv_public_id):
    """Get conversation messages with live citation snapshots (strictly owner-only)."""
    conv = AIConversation.query.filter_by(public_id=conv_public_id, user_id=current_user.id).first()
    if not conv:
        abort(404)

    msgs_out = []
    for msg in conv.messages.order_by(AIMessage.created_at.asc()).all():
        cits = [serialize_snapshot_citation(c, lang=msg.language) for c in msg.citations.all()]
        fb = msg.feedbacks.filter_by(user_id=current_user.id).first()
        msgs_out.append({
            'id': msg.public_id,
            'role': msg.role,
            'content': msg.content,
            'status': msg.status,
            'language': msg.language,
            'model': msg.model,
            'latency_ms': msg.latency_ms,
            'citations': cits,
            'feedback': {'rating': fb.rating, 'reason': fb.reason} if fb else None,
            'created_at': msg.created_at.isoformat() if msg.created_at else None,
        })

    return jsonify({
        'status': 'success',
        'conversation': {'id': conv.public_id, 'title': conv.title},
        'messages': msgs_out,
    })


@ai_bp.route('/api/conversations/<conv_public_id>', methods=['DELETE'])
@login_required
@permission_required('ai.lihat_riwayat_sendiri')
def api_delete_conversation(conv_public_id):
    """Delete a conversation (owner or Admin with ai.lihat_semua_riwayat)."""
    conv = AIConversation.query.filter_by(public_id=conv_public_id).first()
    if not conv:
        abort(404)
    if conv.user_id != current_user.id and not current_user.has_permission('ai.lihat_semua_riwayat'):
        abort(404)

    db.session.delete(conv)
    db.session.commit()
    return jsonify({'status': 'success'})


@ai_bp.route('/api/feedback', methods=['POST'])
@login_required
@permission_required('ai.gunakan')
def api_feedback():
    """Submit thumbs up/down feedback on an assistant message owned by current_user."""
    payload = request.get_json(silent=True) or {}
    msg_pid = (payload.get('message_id') or '').strip()
    rating = (payload.get('rating') or '').strip().lower()
    reason = (payload.get('reason') or '').strip()[:64]
    comment = (payload.get('comment') or '').strip()[:500]

    if rating not in ('up', 'down') or not msg_pid:
        return jsonify({'status': 'error', 'error': _('Parameter umpan balik tidak valid.')}), 400

    msg = AIMessage.query.filter_by(public_id=msg_pid, role='assistant').first()
    if not msg or not msg.conversation or msg.conversation.user_id != current_user.id:
        abort(404)

    existing = AIFeedback.query.filter_by(message_id=msg.id, user_id=current_user.id).first()
    if existing:
        existing.rating = rating
        existing.reason = reason
        existing.comment = comment
    else:
        db.session.add(AIFeedback(
            message_id=msg.id,
            user_id=current_user.id,
            rating=rating,
            reason=reason,
            comment=comment,
        ))
    db.session.commit()

    log_action(
        current_user.id,
        'ai.feedback',
        detail=f'msg={msg.public_id} rating={rating} reason={reason}',
        ip_address=request.remote_addr or '',
    )
    return jsonify({'status': 'success', 'rating': rating})


RECOMMENDED_CPU_MODELS = [
    {'name': 'gemma3:4b', 'label': 'gemma3:4b (~3.4 GB · Rekomendasi CPU: Seimbang & Akurat)'},
    {'name': 'qwen2.5:3b-instruct', 'label': 'qwen2.5:3b-instruct (~1.9 GB · Cepat & Ringan)'},
    {'name': 'qwen3:4b', 'label': 'qwen3:4b (~2.5 GB · Penalaran 4B)'},
    {'name': 'qwen2.5:7b-instruct', 'label': 'qwen2.5:7b-instruct (~4.7 GB · Akurasi Tinggi / Berat di CPU)'},
]

_MODEL_TAG_RE = re.compile(r'^[A-Za-z0-9._:/-]+$')


def _is_embedding_model_name(name: str) -> bool:
    low = (name or '').lower()
    return 'embed' in low or low.startswith('bge-m3')


def _save_ai_setting(key: str, val: str, user_id: int) -> None:
    """Upsert a single AISetting key without committing yet."""
    setting = db.session.get(AISetting, key)
    if setting:
        setting.value = val
        setting.updated_by = user_id
    else:
        db.session.add(AISetting(key=key, value=val, updated_by=user_id))


@ai_bp.route('/admin', methods=['GET', 'POST'])
@login_required
@permission_required('ai.kelola')
def admin_page():
    """Admin AI Status & Configuration page."""
    if request.method == 'POST':
        action = request.form.get('action', 'save_settings')
        if action == 'save_settings':
            updates = {
                'AI_RELEVANCE_THRESHOLD': request.form.get('relevance_threshold', '0.35').strip(),
                'AI_CLOUD_PROVIDER_ENABLED': 'true' if request.form.get('cloud_enabled') == 'on' else 'false',
                'AI_STORE_QUERY_TEXT': 'true' if request.form.get('store_query_text') == 'on' else 'false',
                'AI_QUERY_LOG_RETENTION_DAYS': request.form.get('retention_days', '90').strip(),
            }
            custom_llm = request.form.get('custom_llm_model', '').strip()
            selected_llm = custom_llm or request.form.get('llm_model', '').strip()
            if selected_llm:
                if not _MODEL_TAG_RE.match(selected_llm):
                    flash(_('Format nama model Ollama tidak valid.'), 'error')
                    return redirect(url_for('ai.admin_page'))
                updates['AI_LLM_MODEL'] = selected_llm

            for key, val in updates.items():
                _save_ai_setting(key, val, current_user.id)
            db.session.commit()

            log_action(
                current_user.id,
                'ai.settings_changed',
                detail=(
                    f'Update AI settings: model={updates.get("AI_LLM_MODEL", "-")}, '
                    f'threshold={updates["AI_RELEVANCE_THRESHOLD"]}, '
                    f'cloud={updates["AI_CLOUD_PROVIDER_ENABLED"]}'
                ),
                ip_address=request.remote_addr or '',
            )
            flash(_('Pengaturan Asisten AI berhasil disimpan.'), 'success')
            return redirect(url_for('ai.admin_page'))

        if action == 'pull_model':
            from app.ai.providers.ollama import OllamaProvider
            from app.ai.providers.base import ProviderError
            custom_pull = request.form.get('custom_pull_model', '').strip()
            pull_name = custom_pull or request.form.get('pull_model_name', '').strip()
            if not pull_name or not _MODEL_TAG_RE.match(pull_name):
                flash(_('Nama model Ollama tidak valid.'), 'error')
                return redirect(url_for('ai.admin_page'))

            ollama_url = get_ai_setting('OLLAMA_BASE_URL', 'http://ollama:11434')
            activate = request.form.get('activate_after_pull') == 'on'
            try:
                OllamaProvider(base_url=ollama_url).pull_model(pull_name, timeout=600.0)
                if activate:
                    _save_ai_setting('AI_LLM_MODEL', pull_name, current_user.id)
                    db.session.commit()
                log_action(
                    current_user.id,
                    'ai.settings_changed',
                    detail=f'Pulled Ollama model={pull_name}, activated={activate}',
                    ip_address=request.remote_addr or '',
                )
                if activate:
                    flash(_('Model "%(model)s" berhasil diunduh dan langsung diaktifkan.', model=pull_name), 'success')
                else:
                    flash(_('Model "%(model)s" berhasil diunduh ke Ollama.', model=pull_name), 'success')
            except ProviderError as exc:
                flash(_('Gagal mengunduh model "%(model)s": %(err)s', model=pull_name, err=str(exc)), 'error')
            return redirect(url_for('ai.admin_page'))

        if action == 'reindex_all':
            from app.ai.ingestion.triggers import enqueue_reindex_all
            queued_count = enqueue_reindex_all()
            log_action(
                current_user.id,
                'ai.reindex',
                detail=f'Reindex semua dokumen aktif ({queued_count} antrean)',
                ip_address=request.remote_addr or '',
            )
            flash(_('%(count)d dokumen berhasil dimasukkan ke antrean reindex.', count=queued_count), 'success')
            return redirect(url_for('ai.admin_page'))

        if action == 'retry_job':
            from app.ai.ingestion.triggers import retry_ingestion_job
            job_id = request.form.get('job_id', type=int)
            if job_id and retry_ingestion_job(job_id):
                log_action(
                    current_user.id,
                    'ai.reindex',
                    detail=f'Retry failed ingestion job #{job_id}',
                    ip_address=request.remote_addr or '',
                )
                flash(_('Job #%(id)s dimasukkan kembali ke antrean.', id=job_id), 'success')
            else:
                flash(_('Job tidak ditemukan.'), 'error')
            return redirect(url_for('ai.admin_page'))

        if action == 'reindex_doc':
            from app.ai.ingestion.triggers import enqueue_ingestion_job_safe
            doc_id = request.form.get('document_id', type=int)
            doc_obj = db.session.get(Document, doc_id) if doc_id else None
            if doc_obj and not doc_obj.is_deleted and doc_obj.current_version:
                enqueue_ingestion_job_safe(doc_obj, doc_obj.current_version, force_requeue=True)
                log_action(
                    current_user.id,
                    'ai.reindex',
                    document_id=doc_obj.id,
                    version_id=doc_obj.current_version_id,
                    detail=f'Reindex manual dari Pengaturan AI: {doc_obj.title}',
                    ip_address=request.remote_addr or '',
                )
                flash(_('Dokumen "%(title)s" dimasukkan ke antrean reindex AI.', title=doc_obj.title), 'success')
            else:
                flash(_('Dokumen tidak valid atau tidak memiliki versi aktif.'), 'error')
            return redirect(url_for('ai.admin_page'))

        if action == 'purge_expired':
            days = _as_int(get_ai_setting('AI_QUERY_LOG_RETENTION_DAYS', 90), 90)
            deleted_cnt = purge_expired_ai_history(days)
            log_action(
                current_user.id,
                'ai.settings_changed',
                detail=f'Purged {deleted_cnt} expired AI conversations (>{days}d)',
                ip_address=request.remote_addr or '',
            )
            flash(_('%(count)d riwayat percakapan kedaluwarsa dihapus.', count=deleted_cnt), 'success')
            return redirect(url_for('ai.admin_page'))

    status_info = collect_ai_service_status()
    raw_models = status_info.get('services', {}).get('ollama', {}).get('models') or []
    installed_llm_models = [m for m in raw_models if not _is_embedding_model_name(m)]
    installed_set = set(installed_llm_models)
    recommended_uninstalled = [m for m in RECOMMENDED_CPU_MODELS if m['name'] not in installed_set]
    failed_jobs = (
        IngestionJob.query.filter_by(status='failed')
        .order_by(IngestionJob.created_at.desc())
        .limit(20)
        .all()
    )
    no_text_jobs = (
        IngestionJob.query.filter_by(status='no_text')
        .order_by(IngestionJob.created_at.desc())
        .limit(10)
        .all()
    )
    all_indexable_docs = (
        Document.query.filter(Document.is_deleted.is_(False), Document.ai_indexable.is_(True))
        .order_by(Document.title.asc())
        .all()
    )

    unanswered_questions = []
    if current_user.has_permission('ai.lihat_semua_riwayat'):
        refused_msgs = (
            AIMessage.query.filter_by(role='assistant', status='refused')
            .order_by(AIMessage.created_at.desc())
            .limit(15)
            .all()
        )
        for r_msg in refused_msgs:
            # Find preceding user message in the same conversation
            u_msg = (
                AIMessage.query.filter(
                    AIMessage.conversation_id == r_msg.conversation_id,
                    AIMessage.role == 'user',
                    AIMessage.id < r_msg.id,
                )
                .order_by(AIMessage.id.desc())
                .first()
            )
            unanswered_questions.append({
                'question': u_msg.content if u_msg else '-',
                'user': r_msg.conversation.user if r_msg.conversation else None,
                'language': r_msg.language,
                'created_at': r_msg.created_at,
            })

    return render_template(
        'ai/admin.html',
        ai_status=status_info,
        installed_llm_models=installed_llm_models,
        recommended_models=RECOMMENDED_CPU_MODELS,
        recommended_uninstalled=recommended_uninstalled,
        failed_jobs=failed_jobs,
        no_text_jobs=no_text_jobs,
        all_indexable_docs=all_indexable_docs,
        unanswered_questions=unanswered_questions,
    )
