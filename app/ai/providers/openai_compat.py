"""
Optional OpenAI-compatible Cloud LLM Provider.
DISABLED BY DEFAULT. Never transmits documents classified as 'terbatas' or 'rahasia'.
"""
import time
from typing import Iterable, Iterator, List, Optional
import httpx

from app.ai.providers.base import (
    LLMProvider,
    ChatMessage,
    LLMResponse,
    ProviderHealth,
    ProviderUnavailableError,
    ProviderTimeoutError,
    ClassificationViolationError,
)

DISALLOWED_CLOUD_CLASSIFICATIONS = {'terbatas', 'rahasia'}


def ensure_cloud_classification_allowed(classifications: Iterable[str]) -> None:
    """Block cloud transmission if any context item is classified Terbatas or Rahasia."""
    for cls in classifications:
        if (cls or '').strip().lower() in DISALLOWED_CLOUD_CLASSIFICATIONS:
            raise ClassificationViolationError(
                f'Document classification "{cls}" cannot be transmitted to external cloud providers.'
            )


class OpenAICompatibleProvider(LLMProvider):
    provider_name = 'openai_compat'
    is_cloud = True

    def __init__(
        self,
        api_base: str,
        api_key: str,
        model: str,
        timeout: float = 60.0,
    ):
        self.api_base = api_base.rstrip('/')
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def _headers(self):
        headers = {'Content-Type': 'application/json'}
        if self.api_key:
            headers['Authorization'] = f'Bearer {self.api_key}'
        return headers

    def healthcheck(self) -> ProviderHealth:
        if not self.api_base or not self.model:
            return ProviderHealth(
                name='openai_compat',
                healthy=False,
                status='disabled',
                detail='Cloud API base URL or model not configured',
            )
        t0 = time.monotonic()
        try:
            with httpx.Client(base_url=self.api_base, timeout=5.0, headers=self._headers()) as client:
                resp = client.get('/models')
                resp.raise_for_status()
            return ProviderHealth(
                name='openai_compat',
                healthy=True,
                status='ok',
                detail='Reachable (Terbatas/Rahasia strictly blocked)',
                models=[self.model],
                latency_ms=int((time.monotonic() - t0) * 1000),
            )
        except Exception as exc:
            return ProviderHealth(
                name='openai_compat',
                healthy=False,
                status='unavailable',
                detail=str(exc),
            )

    def chat(
        self,
        messages: List[ChatMessage],
        temperature: float = 0.1,
        max_tokens: int = 1024,
        timeout: Optional[float] = None,
        source_classifications: Optional[Iterable[str]] = None,
    ) -> LLMResponse:
        if source_classifications:
            ensure_cloud_classification_allowed(source_classifications)

        effective_timeout = timeout or self.timeout
        payload = {
            'model': self.model,
            'messages': [{'role': m.role, 'content': m.content} for m in messages],
            'temperature': temperature,
            'max_tokens': max_tokens,
            'stream': False,
        }
        t0 = time.monotonic()
        try:
            with httpx.Client(base_url=self.api_base, timeout=effective_timeout, headers=self._headers()) as client:
                resp = client.post('/chat/completions', json=payload)
                resp.raise_for_status()
                data = resp.json()
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f'Cloud LLM timeout after {effective_timeout}s') from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Cloud LLM unavailable: {exc}') from exc

        latency_ms = int((time.monotonic() - t0) * 1000)
        choice = (data.get('choices') or [{}])[0]
        content = (choice.get('message') or {}).get('content', '')
        usage = data.get('usage') or {}
        return LLMResponse(
            text=content,
            model=data.get('model', self.model),
            latency_ms=latency_ms,
            prompt_tokens=int(usage.get('prompt_tokens') or 0),
            completion_tokens=int(usage.get('completion_tokens') or 0),
            raw=data,
        )

    def chat_stream(
        self,
        messages: List[ChatMessage],
        temperature: float = 0.1,
        max_tokens: int = 1024,
        timeout: Optional[float] = None,
        source_classifications: Optional[Iterable[str]] = None,
    ) -> Iterator[str]:
        if source_classifications:
            ensure_cloud_classification_allowed(source_classifications)
        resp = self.chat(messages, temperature=temperature, max_tokens=max_tokens, timeout=timeout)
        if resp.text:
            yield resp.text
