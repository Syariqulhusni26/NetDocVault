"""
Abstract base interfaces and data types for AI providers.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Iterator, List, Optional, Tuple, Dict, Any


class ProviderError(Exception):
    """Base error for AI provider operations."""


class ProviderUnavailableError(ProviderError):
    """Raised when the provider endpoint cannot be reached or is unhealthy."""


class ProviderTimeoutError(ProviderError):
    """Raised when an AI provider call exceeds timeout."""


class ClassificationViolationError(ProviderError):
    """Raised when restricted/secret data would be sent to a disallowed cloud provider."""


@dataclass
class ChatMessage:
    role: str  # 'system', 'user', 'assistant'
    content: str


@dataclass
class LLMResponse:
    text: str
    model: str
    latency_ms: int
    prompt_tokens: int = 0
    completion_tokens: int = 0
    raw: Optional[Dict[str, Any]] = None


@dataclass
class ProviderHealth:
    name: str
    healthy: bool
    status: str  # 'ok', 'degraded', 'unavailable', 'disabled'
    detail: str = ''
    models: List[str] = field(default_factory=list)
    latency_ms: Optional[int] = None


class LLMProvider(ABC):
    """Abstract interface for text generation / chat models."""

    provider_name: str = 'base'
    is_cloud: bool = False

    @abstractmethod
    def chat(
        self,
        messages: List[ChatMessage],
        temperature: float = 0.1,
        max_tokens: int = 1024,
        timeout: Optional[float] = None,
    ) -> LLMResponse:
        """Execute a synchronous chat completion."""

    @abstractmethod
    def chat_stream(
        self,
        messages: List[ChatMessage],
        temperature: float = 0.1,
        max_tokens: int = 1024,
        timeout: Optional[float] = None,
    ) -> Iterator[str]:
        """Stream incremental text chunks from a chat completion."""

    @abstractmethod
    def healthcheck(self) -> ProviderHealth:
        """Check connectivity and model availability without throwing."""


class EmbeddingProvider(ABC):
    """Abstract interface for dense text embedding models."""

    provider_name: str = 'base'

    @abstractmethod
    def embed(self, text: str, timeout: Optional[float] = None) -> List[float]:
        """Compute embedding vector for a single string."""

    @abstractmethod
    def embed_batch(self, texts: List[str], timeout: Optional[float] = None) -> List[List[float]]:
        """Compute embedding vectors for a batch of strings."""

    @abstractmethod
    def healthcheck(self) -> ProviderHealth:
        """Check embedding service health."""


class RerankerProvider(ABC):
    """Abstract interface for cross-encoder reranking."""

    @abstractmethod
    def rerank(
        self,
        query: str,
        documents: List[str],
        top_n: int = 6,
        timeout: Optional[float] = None,
    ) -> List[Tuple[int, float]]:
        """Return list of (doc_index, relevance_score) sorted descending."""

    @abstractmethod
    def healthcheck(self) -> ProviderHealth:
        """Check reranker availability."""
