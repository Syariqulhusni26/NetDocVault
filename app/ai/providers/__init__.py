"""
Provider abstractions and factory helpers for LLM, Embedding, and Reranker backends.
"""
from app.ai.providers.base import (
    ProviderError,
    ProviderUnavailableError,
    ProviderTimeoutError,
    ClassificationViolationError,
    ChatMessage,
    LLMResponse,
    ProviderHealth,
    LLMProvider,
    EmbeddingProvider,
    RerankerProvider,
)
from app.ai.providers.ollama import OllamaProvider
from app.ai.providers.openai_compat import OpenAICompatibleProvider
from app.ai.providers.reranker import NoopRerankerProvider, HttpRerankerProvider

__all__ = [
    'ProviderError',
    'ProviderUnavailableError',
    'ProviderTimeoutError',
    'ClassificationViolationError',
    'ChatMessage',
    'LLMResponse',
    'ProviderHealth',
    'LLMProvider',
    'EmbeddingProvider',
    'RerankerProvider',
    'OllamaProvider',
    'OpenAICompatibleProvider',
    'NoopRerankerProvider',
    'HttpRerankerProvider',
    'get_llm_provider',
    'get_embedding_provider',
    'get_reranker_provider',
]


def get_llm_provider():
    """Return configured LLM provider (Ollama local-first by default)."""
    from app.ai.config import get_ai_setting, _as_bool, _as_float
    cloud_enabled = _as_bool(get_ai_setting('AI_CLOUD_PROVIDER_ENABLED', False), False)
    if cloud_enabled:
        api_base = get_ai_setting('AI_CLOUD_API_BASE', '')
        api_key = get_ai_setting('AI_CLOUD_API_KEY', '')
        model = get_ai_setting('AI_CLOUD_MODEL', '')
        if api_base and model:
            return OpenAICompatibleProvider(
                api_base=api_base,
                api_key=api_key,
                model=model,
                timeout=_as_float(get_ai_setting('AI_LLM_TIMEOUT', 90.0), 90.0),
            )

    return OllamaProvider(
        base_url=get_ai_setting('OLLAMA_BASE_URL', 'http://ollama:11434'),
        llm_model=get_ai_setting('AI_LLM_MODEL', 'qwen2.5:7b-instruct'),
        embed_model=get_ai_setting('AI_EMBEDDING_MODEL', 'bge-m3'),
        llm_timeout=_as_float(get_ai_setting('AI_LLM_TIMEOUT', 90.0), 90.0),
        embed_timeout=_as_float(get_ai_setting('AI_EMBED_TIMEOUT', 60.0), 60.0),
    )


def get_embedding_provider():
    """Return local Ollama embedding provider (embeddings always stay local-first)."""
    from app.ai.config import get_ai_setting, _as_float
    return OllamaProvider(
        base_url=get_ai_setting('OLLAMA_BASE_URL', 'http://ollama:11434'),
        llm_model=get_ai_setting('AI_LLM_MODEL', 'qwen2.5:7b-instruct'),
        embed_model=get_ai_setting('AI_EMBEDDING_MODEL', 'bge-m3'),
        llm_timeout=_as_float(get_ai_setting('AI_LLM_TIMEOUT', 90.0), 90.0),
        embed_timeout=_as_float(get_ai_setting('AI_EMBED_TIMEOUT', 60.0), 60.0),
    )


def get_reranker_provider():
    """Return configured reranker provider or NoopRerankerProvider if disabled."""
    from app.ai.config import get_ai_setting, _as_bool
    enabled = _as_bool(get_ai_setting('AI_RERANKER_ENABLED', False), False)
    url = get_ai_setting('AI_RERANKER_URL', '')
    model = get_ai_setting('AI_RERANKER_MODEL', 'bge-reranker-v2-m3')
    if enabled and url:
        return HttpRerankerProvider(base_url=url, model=model)
    return NoopRerankerProvider()
