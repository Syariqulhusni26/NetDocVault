"""
Optional multilingual reranker provider (e.g. bge-reranker-v2-m3 via local TEI/HTTP endpoint).
"""
import time
from typing import List, Optional, Tuple
import httpx

from app.ai.providers.base import RerankerProvider, ProviderHealth, ProviderUnavailableError


class NoopRerankerProvider(RerankerProvider):
    """Pass-through reranker when reranking is disabled."""

    def rerank(
        self,
        query: str,
        documents: List[str],
        top_n: int = 6,
        timeout: Optional[float] = None,
    ) -> List[Tuple[int, float]]:
        return [(idx, 1.0 / (idx + 1)) for idx in range(min(len(documents), top_n))]

    def healthcheck(self) -> ProviderHealth:
        return ProviderHealth(
            name='reranker',
            healthy=True,
            status='disabled',
            detail='Reranker is disabled by configuration',
        )


class HttpRerankerProvider(RerankerProvider):
    """HTTP client for local TEI / FastAPI BGE-reranker-v2-m3 endpoint."""

    def __init__(self, base_url: str, model: str = 'bge-reranker-v2-m3', timeout: float = 20.0):
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.timeout = timeout

    def healthcheck(self) -> ProviderHealth:
        t0 = time.monotonic()
        try:
            with httpx.Client(base_url=self.base_url, timeout=3.0) as client:
                resp = client.get('/health')
                resp.raise_for_status()
            return ProviderHealth(
                name='reranker',
                healthy=True,
                status='ok',
                detail=f'Model {self.model} ready',
                models=[self.model],
                latency_ms=int((time.monotonic() - t0) * 1000),
            )
        except Exception as exc:
            return ProviderHealth(
                name='reranker',
                healthy=False,
                status='unavailable',
                detail=str(exc),
            )

    def rerank(
        self,
        query: str,
        documents: List[str],
        top_n: int = 6,
        timeout: Optional[float] = None,
    ) -> List[Tuple[int, float]]:
        if not documents:
            return []
        effective_timeout = timeout or self.timeout
        try:
            with httpx.Client(base_url=self.base_url, timeout=effective_timeout) as client:
                resp = client.post(
                    '/rerank',
                    json={'query': query, 'texts': documents, 'truncate': True},
                )
                resp.raise_for_status()
                results = resp.json()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Reranker unavailable: {exc}') from exc

        ranked = [(int(r['index']), float(r['score'])) for r in results]
        ranked.sort(key=lambda item: item[1], reverse=True)
        return ranked[:top_n]
