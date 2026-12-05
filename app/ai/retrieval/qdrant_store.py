"""
Qdrant vector store client wrapper with zero telemetry, payload indexing,
batch upserts, atomic payload activation, and safe healthcheck.
"""
import time
import uuid
from typing import Any, Dict, List, Optional
import httpx

from app.ai.providers.base import ProviderHealth, ProviderUnavailableError


def chunk_uuid_str(public_id: str) -> str:
    """Convert 32-char hex or UUID string into canonical UUID string accepted by Qdrant."""
    return str(uuid.UUID(public_id))


class QdrantStore:
    """HTTP wrapper over Qdrant REST API without external telemetry."""

    def __init__(
        self,
        url: str = 'http://qdrant:6333',
        collection_name: str = 'netdocvault_chunks',
        timeout: float = 10.0,
        transport: Optional[httpx.BaseTransport] = None,
    ):
        self.url = url.rstrip('/')
        self.collection_name = collection_name
        self.timeout = timeout
        self._transport = transport

    def _client(self, timeout: Optional[float] = None) -> httpx.Client:
        kwargs: Dict[str, Any] = {
            'base_url': self.url,
            'timeout': timeout or self.timeout,
            'follow_redirects': False,
        }
        if self._transport is not None:
            kwargs['transport'] = self._transport
        return httpx.Client(**kwargs)

    def healthcheck(self) -> ProviderHealth:
        t0 = time.monotonic()
        try:
            with self._client(min(self.timeout, 3.0)) as client:
                resp = client.get('/healthz')
                resp.raise_for_status()
                col_resp = client.get(f'/collections/{self.collection_name}')
                latency_ms = int((time.monotonic() - t0) * 1000)
                if col_resp.status_code == 200:
                    col_data = col_resp.json().get('result') or {}
                    points_count = col_data.get('points_count', 0)
                    return ProviderHealth(
                        name='qdrant',
                        healthy=True,
                        status='ok',
                        detail=f'Collection {self.collection_name} ({points_count} vectors)',
                        latency_ms=latency_ms,
                    )
                if col_resp.status_code == 404:
                    return ProviderHealth(
                        name='qdrant',
                        healthy=True,
                        status='ok',
                        detail=f'Ready (collection {self.collection_name} not yet created)',
                        latency_ms=latency_ms,
                    )
                return ProviderHealth(
                    name='qdrant',
                    healthy=False,
                    status='degraded',
                    detail=f'HTTP {col_resp.status_code}',
                    latency_ms=latency_ms,
                )
        except Exception as exc:
            return ProviderHealth(
                name='qdrant',
                healthy=False,
                status='unavailable',
                detail=str(exc),
            )

    def ensure_collection(self, vector_size: int) -> None:
        """Create Qdrant collection and payload indexes if they do not exist."""
        try:
            with self._client() as client:
                col_resp = client.get(f'/collections/{self.collection_name}')
                if col_resp.status_code == 404:
                    create_resp = client.put(
                        f'/collections/{self.collection_name}',
                        json={
                            'vectors': {
                                'size': vector_size,
                                'distance': 'Cosine',
                            }
                        },
                    )
                    create_resp.raise_for_status()

                    for field_name, schema in [
                        ('chunk_id', 'integer'),
                        ('document_id', 'integer'),
                        ('version_id', 'integer'),
                        ('is_active', 'bool'),
                        ('classification', 'keyword'),
                        ('category_id', 'integer'),
                    ]:
                        idx_resp = client.put(
                            f'/collections/{self.collection_name}/index',
                            json={'field_name': field_name, 'field_schema': schema},
                        )
                        idx_resp.raise_for_status()
                elif col_resp.status_code >= 400:
                    col_resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Qdrant ensure_collection failed: {exc}') from exc

    def upsert_points(self, points: List[Dict[str, Any]]) -> None:
        """Upsert batch of points `{id, vector, payload}` with wait=true."""
        if not points:
            return
        try:
            with self._client(max(self.timeout, 30.0)) as client:
                for i in range(0, len(points), 64):
                    batch = points[i:i + 64]
                    resp = client.put(
                        f'/collections/{self.collection_name}/points',
                        params={'wait': 'true'},
                        json={'points': batch},
                    )
                    resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Qdrant upsert_points failed: {exc}') from exc

    def set_payload_for_points(self, point_ids: List[str], payload: Dict[str, Any]) -> None:
        """Update payload keys for specific point UUIDs."""
        if not point_ids:
            return
        try:
            with self._client() as client:
                resp = client.post(
                    f'/collections/{self.collection_name}/points/payload',
                    params={'wait': 'true'},
                    json={'payload': payload, 'points': point_ids},
                )
                if resp.status_code == 404:
                    return
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Qdrant set_payload failed: {exc}') from exc

    def set_payload_by_filter(self, filter_must: List[Dict[str, Any]], payload: Dict[str, Any]) -> None:
        """Update payload keys matching a Qdrant filter (e.g. document_id)."""
        try:
            with self._client() as client:
                resp = client.post(
                    f'/collections/{self.collection_name}/points/payload',
                    params={'wait': 'true'},
                    json={'payload': payload, 'filter': {'must': filter_must}},
                )
                if resp.status_code == 404:
                    return
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Qdrant filter payload update failed: {exc}') from exc

    def delete_points(self, point_ids: List[str]) -> None:
        """Delete specific point UUIDs from collection."""
        if not point_ids:
            return
        try:
            with self._client() as client:
                resp = client.post(
                    f'/collections/{self.collection_name}/points/delete',
                    params={'wait': 'true'},
                    json={'points': point_ids},
                )
                if resp.status_code == 404:
                    return
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Qdrant delete_points failed: {exc}') from exc

    def delete_by_version(self, version_id: int) -> None:
        """Delete all points belonging to a document version."""
        try:
            with self._client() as client:
                resp = client.post(
                    f'/collections/{self.collection_name}/points/delete',
                    params={'wait': 'true'},
                    json={'filter': {'must': [{'key': 'version_id', 'match': {'value': version_id}}]}},
                )
                if resp.status_code == 404:
                    return
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Qdrant delete_by_version failed: {exc}') from exc

    def get_vectors_by_ids(self, point_ids: List[str]) -> Dict[str, List[float]]:
        """Retrieve cached embedding vectors by Qdrant point IDs."""
        if not point_ids:
            return {}
        try:
            with self._client() as client:
                resp = client.post(
                    f'/collections/{self.collection_name}/points',
                    json={'ids': point_ids, 'with_vector': True, 'with_payload': False},
                )
                if resp.status_code == 404:
                    return {}
                resp.raise_for_status()
                results = resp.json().get('result') or []
                return {
                    str(item['id']): item['vector']
                    for item in results
                    if item.get('vector')
                }
        except Exception:
            return {}

    def search_points(
        self,
        query_vector: List[float],
        allowed_doc_ids: List[int],
        top_k: int = 12,
    ) -> List[Dict[str, Any]]:
        """Dense vector search pre-filtered to is_active=True and allowed_doc_ids."""
        if not query_vector or not allowed_doc_ids:
            return []
        try:
            with self._client() as client:
                resp = client.post(
                    f'/collections/{self.collection_name}/points/search',
                    json={
                        'vector': query_vector,
                        'limit': top_k,
                        'with_payload': True,
                        'with_vector': False,
                        'filter': {
                            'must': [
                                {'key': 'is_active', 'match': {'value': True}},
                                {'key': 'document_id', 'match': {'any': allowed_doc_ids}},
                            ]
                        },
                    },
                )
                if resp.status_code == 404:
                    return []
                resp.raise_for_status()
                results = resp.json().get('result') or []
                hits = []
                for item in results:
                    payload = item.get('payload') or {}
                    chunk_id = payload.get('chunk_id')
                    if chunk_id is not None:
                        hits.append({
                            'chunk_id': int(chunk_id),
                            'document_id': int(payload.get('document_id', 0)),
                            'version_id': int(payload.get('version_id', 0)),
                            'score': float(item.get('score', 0.0)),
                        })
                return hits
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f'Qdrant search failed: {exc}') from exc
