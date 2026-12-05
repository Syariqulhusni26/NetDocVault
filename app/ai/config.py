"""
Centralized configuration for the NetDocVault AI Document Assistant.
All values can be overridden via environment variables or Flask app.config.
"""
import os


def _as_bool(val, default=False):
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ('1', 'true', 'yes', 'on')


def _as_int(val, default):
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _as_float(val, default):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


CLASSIFICATION_LEVELS = {
    'publik': 0,
    'internal': 1,
    'terbatas': 2,
    'rahasia': 3,
}

CLASSIFICATION_ORDER = ['publik', 'internal', 'terbatas', 'rahasia']

DEFAULT_SECRET_PATTERNS = [
    r'(?im)^(.*\b(?:password|passwd|secret|community|snmp-server\s+community|pre-shared-key|psk|api[_-]?key|auth[_-]?key|access[_-]?token|private[_-]?key|enable\s+secret|wpa-psk|shared-secret|hash)\b\s*[:=]?\s*)(.+)$',
    r'(?i)(Bearer\s+)[A-Za-z0-9\-._~+/]+=*',
    r'(?i)(Authorization\s*:\s*Basic\s+)[A-Za-z0-9+/=]+',
]


class AIConfig:
    """Configuration defaults for AI / RAG subsystem."""

    AI_ENABLED = _as_bool(os.environ.get('AI_ENABLED'), False)

    # Local-first providers (Ollama & Qdrant)
    OLLAMA_BASE_URL = os.environ.get('OLLAMA_BASE_URL', 'http://ollama:11434').rstrip('/')
    QDRANT_URL = os.environ.get('QDRANT_URL', 'http://qdrant:6333').rstrip('/')
    QDRANT_COLLECTION = os.environ.get('QDRANT_COLLECTION', 'netdocvault_chunks')
    QDRANT_TIMEOUT = _as_float(os.environ.get('QDRANT_TIMEOUT'), 10.0)

    # Models
    AI_EMBEDDING_MODEL = os.environ.get('AI_EMBEDDING_MODEL', 'bge-m3')
    AI_LLM_MODEL = os.environ.get('AI_LLM_MODEL', 'qwen2.5:7b-instruct')
    AI_RERANKER_ENABLED = _as_bool(os.environ.get('AI_RERANKER_ENABLED'), False)
    AI_RERANKER_MODEL = os.environ.get('AI_RERANKER_MODEL', 'bge-reranker-v2-m3')
    AI_RERANKER_URL = os.environ.get('AI_RERANKER_URL', '').rstrip('/')

    # Optional Cloud Provider (Disabled by default; strictly blocks Terbatas/Rahasia)
    AI_CLOUD_PROVIDER_ENABLED = _as_bool(os.environ.get('AI_CLOUD_PROVIDER_ENABLED'), False)
    AI_CLOUD_API_BASE = os.environ.get('AI_CLOUD_API_BASE', '').rstrip('/')
    AI_CLOUD_API_KEY = os.environ.get('AI_CLOUD_API_KEY', '')
    AI_CLOUD_MODEL = os.environ.get('AI_CLOUD_MODEL', '')

    # Retrieval & Generation
    AI_RELEVANCE_THRESHOLD = _as_float(os.environ.get('AI_RELEVANCE_THRESHOLD'), 0.35)
    AI_TOP_K_DENSE = _as_int(os.environ.get('AI_TOP_K_DENSE'), 12)
    AI_TOP_K_FTS = _as_int(os.environ.get('AI_TOP_K_FTS'), 12)
    AI_TOP_N_CONTEXT = _as_int(os.environ.get('AI_TOP_N_CONTEXT'), 6)
    AI_MAX_CONTEXT_TOKENS = _as_int(os.environ.get('AI_MAX_CONTEXT_TOKENS'), 3000)
    AI_LLM_TEMPERATURE = _as_float(os.environ.get('AI_LLM_TEMPERATURE'), 0.1)
    AI_LLM_MAX_TOKENS = _as_int(os.environ.get('AI_LLM_MAX_TOKENS'), 1024)
    AI_LLM_TIMEOUT = _as_float(os.environ.get('AI_LLM_TIMEOUT'), 90.0)
    AI_EMBED_TIMEOUT = _as_float(os.environ.get('AI_EMBED_TIMEOUT'), 60.0)
    AI_STREAMING_ENABLED = _as_bool(os.environ.get('AI_STREAMING_ENABLED'), True)

    # Validation & Limits
    AI_MAX_QUESTION_CHARS = _as_int(os.environ.get('AI_MAX_QUESTION_CHARS'), 1000)
    AI_RATE_LIMIT = os.environ.get('AI_RATE_LIMIT', '20 per minute')

    # Ingestion & Worker
    AI_PIPELINE_VERSION = os.environ.get('AI_PIPELINE_VERSION', 'v1')
    AI_MAX_FILE_PAGES = _as_int(os.environ.get('AI_MAX_FILE_PAGES'), 300)
    AI_INGEST_TIMEOUT_SEC = _as_int(os.environ.get('AI_INGEST_TIMEOUT_SEC'), 180)
    AI_OCR_MIN_CHARS_PER_PAGE = _as_int(os.environ.get('AI_OCR_MIN_CHARS_PER_PAGE'), 40)
    AI_WORKER_POLL_INTERVAL = _as_float(os.environ.get('AI_WORKER_POLL_INTERVAL'), 3.0)
    AI_WORKER_STALE_LOCK_SEC = _as_int(os.environ.get('AI_WORKER_STALE_LOCK_SEC'), 600)
    AI_CHUNK_TARGET_TOKENS = _as_int(os.environ.get('AI_CHUNK_TARGET_TOKENS'), 420)
    AI_CHUNK_MAX_TOKENS = _as_int(os.environ.get('AI_CHUNK_MAX_TOKENS'), 500)
    AI_CHUNK_OVERLAP_TOKENS = _as_int(os.environ.get('AI_CHUNK_OVERLAP_TOKENS'), 50)

    # Privacy & Retention
    AI_QUERY_LOG_RETENTION_DAYS = _as_int(os.environ.get('AI_QUERY_LOG_RETENTION_DAYS'), 90)
    AI_STORE_QUERY_TEXT = _as_bool(os.environ.get('AI_STORE_QUERY_TEXT'), True)

    # Secret Masking Patterns
    AI_SECRET_PATTERNS = DEFAULT_SECRET_PATTERNS


def get_ai_setting(key, default=None, app_config=None):
    """Retrieve effective AI setting from DB ai_settings -> Flask config -> AIConfig."""
    try:
        from models import AISetting
        row = AISetting.query.filter_by(key=key).first()
        if row is not None and row.value is not None and row.value != '':
            return row.value
    except Exception:
        pass

    if app_config and key in app_config:
        return app_config[key]

    try:
        from flask import current_app
        if current_app and key in current_app.config:
            return current_app.config[key]
    except Exception:
        pass

    return getattr(AIConfig, key, default)
