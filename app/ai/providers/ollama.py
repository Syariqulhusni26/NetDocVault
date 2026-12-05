"""
Local-first Ollama provider for LLM generation and dense embeddings.
Zero telemetry, no external internet calls, exponential backoff for embeddings.
"""
import json
import time
from typing import Iterator, List, Optional
import httpx

from app.ai.providers.base import (
    LLMProvider,
    EmbeddingProvider,
    ChatMessage,
    LLMResponse,
    ProviderHealth,
    ProviderUnavailableError,
    ProviderTimeoutError,
    ProviderError,
)


class OllamaProvider(LLMProvider, EmbeddingProvider):
    provider_name = 'ollama'
    is_cloud = False

    def __init__(
        self,
        base_url: str = 'http://ollama:11434',
        llm_model: str = 'qwen2.5:7b-instruct',
        embed_model: str = 'bge-m3',
        llm_timeout: float = 90.0,
        embed_timeout: float = 60.0,
        transport: Optional[httpx.BaseTransport] = None,
    ):
        self.base_url = base_url.rstrip('/')
        self.llm_model = llm_model
        self.embed_model = embed_model
        self.llm_timeout = llm_timeout
        self.embed_timeout = embed_timeout
        self._transport = transport

    def _client(self, timeout: float) -> httpx.Client:
        kwargs = {'base_url': self.base_url, 'timeout': timeout, 'follow_redirects': False}
        if self._transport is not None:
            kwargs['transport'] = self._transport
        return httpx.Client(**kwargs)

    def list_models(self, timeout: float = 5.0) -> List[str]:
        with self._client(timeout) as client:
            resp = client.get('/api/tags')
            resp.raise_for_status()
            data = resp.json()
            return [m.get('name', '') for m in data.get('models', []) if m.get('name')]

    def healthcheck(self) -> ProviderHealth:
        t0 = time.monotonic()
        try:
            models = self.list_models(timeout=3.0)
            latency_ms = int((time.monotonic() - t0) * 1000)
            has_llm = any(m == self.llm_model or m.startswith(f'{self.llm_model}:') for m in models)
            has_embed = any(m == self.embed_model or m.startswith(f'{self.embed_model}:') for m in models)
            if has_llm and has_embed:
                return ProviderHealth(
                    name='ollama',
                    healthy=True,
                    status='ok',
                    detail=f'{len(models)} models ready',
                    models=models,
                    latency_ms=latency_ms,
                )
            missing = []
            if not has_llm:
                missing.append(self.llm_model)
            if not has_embed:
                missing.append(self.embed_model)
            return ProviderHealth(
                name='ollama',
                healthy=False,
                status='degraded',
                detail=f'Missing models: {", ".join(missing)}',
                models=models,
                latency_ms=latency_ms,
            )
        except Exception as exc:
            return ProviderHealth(
                name='ollama',
                healthy=False,
                status='unavailable',
                detail=str(exc),
                models=[],
            )

    def chat(
        self,
        messages: List[ChatMessage],
        temperature: float = 0.1,
        max_tokens: int = 1024,
        timeout: Optional[float] = None,
    ) -> LLMResponse:
        effective_timeout = timeout or self.llm_timeout
        payload = {
            'model': self.llm_model,
            'messages': [{'role': m.role, 'content': m.content} for m in messages],
            'stream': False,
            'options': {
                'temperature': temperature,
                'num_predict': max_tokens,
                'num_ctx': 8192,
            },
        }
        t0 = time.monotonic()
        try:
            with self._client(effective_timeout) as client:
                resp = client.post('/api/chat', json=payload)
                resp.raise_for_status()
                data = resp.json()
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f'Ollama chat timeout after {effective_timeout}s') from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Ollama unavailable: {exc}') from exc

        latency_ms = int((time.monotonic() - t0) * 1000)
        message_obj = data.get('message') or {}
        raw_text = message_obj.get('content', '') or ''
        # Strip reasoning model <think>...</think> blocks if present
        if '<think>' in raw_text:
            import re as _re
            raw_text = _re.sub(r'<think>.*?</think>', '', raw_text, flags=_re.DOTALL).strip()
        return LLMResponse(
            text=raw_text,
            model=data.get('model', self.llm_model),
            latency_ms=latency_ms,
            prompt_tokens=int(data.get('prompt_eval_count') or 0),
            completion_tokens=int(data.get('eval_count') or 0),
            raw=data,
        )

    def chat_stream(
        self,
        messages: List[ChatMessage],
        temperature: float = 0.1,
        max_tokens: int = 1024,
        timeout: Optional[float] = None,
    ) -> Iterator[str]:
        effective_timeout = timeout or self.llm_timeout
        payload = {
            'model': self.llm_model,
            'messages': [{'role': m.role, 'content': m.content} for m in messages],
            'stream': True,
            'options': {
                'temperature': temperature,
                'num_predict': max_tokens,
                'num_ctx': 8192,
            },
        }
        try:
            with self._client(effective_timeout) as client:
                with client.stream('POST', '/api/chat', json=payload) as resp:
                    resp.raise_for_status()
                    for line in resp.iter_lines():
                        if not line:
                            continue
                        chunk = json.loads(line)
                        content = (chunk.get('message') or {}).get('content', '')
                        if content:
                            yield content
                        if chunk.get('done'):
                            break
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f'Ollama stream timeout after {effective_timeout}s') from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Ollama stream unavailable: {exc}') from exc

    def embed(self, text: str, timeout: Optional[float] = None) -> List[float]:
        vectors = self.embed_batch([text], timeout=timeout)
        return vectors[0]

    def embed_batch(self, texts: List[str], timeout: Optional[float] = None) -> List[List[float]]:
        if not texts:
            return []
        effective_timeout = timeout or self.embed_timeout
        last_exc = None
        for attempt in range(3):
            try:
                with self._client(effective_timeout) as client:
                    resp = client.post(
                        '/api/embed',
                        json={'model': self.embed_model, 'input': texts},
                    )
                    if resp.status_code == 404:
                        # Compatibility fallback for older Ollama (<0.2)
                        vectors = []
                        for item in texts:
                            r_old = client.post(
                                '/api/embeddings',
                                json={'model': self.embed_model, 'prompt': item},
                            )
                            r_old.raise_for_status()
                            vectors.append(r_old.json()['embedding'])
                        return vectors
                    resp.raise_for_status()
                    data = resp.json()
                    embeddings = data.get('embeddings')
                    if not embeddings or len(embeddings) != len(texts):
                        raise ProviderError('Unexpected embedding count returned by Ollama')
                    return embeddings
            except httpx.TimeoutException as exc:
                last_exc = ProviderTimeoutError(f'Ollama embed timeout: {exc}')
            except httpx.HTTPError as exc:
                last_exc = ProviderUnavailableError(f'Ollama embed unavailable: {exc}')
            except ProviderError as exc:
                last_exc = exc

            if attempt < 2:
                time.sleep(0.5 * (2 ** attempt))

        raise last_exc

    def pull_model(self, model_name: str, timeout: float = 600.0) -> dict:
        """Pull an Ollama model synchronously via /api/pull so admins can switch models from UI."""
        model = (model_name or '').strip()
        if not model:
            raise ProviderError('Model name cannot be empty')
        try:
            with self._client(timeout) as client:
                resp = client.post('/api/pull', json={'name': model, 'stream': False})
                resp.raise_for_status()
                return resp.json() if resp.content else {'status': 'success'}
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f'Ollama pull timeout for {model}: {exc}') from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Ollama pull failed for {model}: {exc}') from exc
