"""
Security, RBAC single-source-of-truth integration, classification clearance,
and secret masking for NetDocVault AI Document Assistant.
"""
import re
from typing import Iterable, List, Optional
from models import Document, User
from services.permissions import get_accessible_document_ids
from app.ai.config import CLASSIFICATION_LEVELS, DEFAULT_SECRET_PATTERNS


def get_user_clearance(user: Optional[User]) -> int:
    """Return numeric clearance level (0..3) for user."""
    if not user or not getattr(user, 'is_authenticated', False):
        return -1
    if getattr(user, 'clearance_level', None) is not None:
        return int(user.clearance_level)
    return 3 if getattr(user, 'role', 'user') == 'admin' else 1


def classification_to_level(classification: Optional[str]) -> int:
    """Map document classification label to numeric level."""
    return CLASSIFICATION_LEVELS.get((classification or 'internal').strip().lower(), 1)


def user_can_access_classification(user: Optional[User], classification: Optional[str]) -> bool:
    """Verify whether user's clearance allows reading document classification."""
    return get_user_clearance(user) >= classification_to_level(classification)


def get_ai_accessible_document_ids(
    user: Optional[User],
    category_id: Optional[int] = None,
    document_id: Optional[int] = None,
) -> List[int]:
    """Return document IDs eligible for AI retrieval for the given user.

    Combines:
    1) Single source of truth `get_accessible_document_ids(user, ...)`
    2) Document `ai_indexable == True` and `current_version_id IS NOT NULL`
    3) Document `classification` <= user's `clearance_level`
    """
    base_ids = get_accessible_document_ids(user, category_id=category_id, document_id=document_id)
    if not base_ids:
        return []

    max_level = get_user_clearance(user)
    allowed_classifications = [
        label for label, lvl in CLASSIFICATION_LEVELS.items() if lvl <= max_level
    ]
    if not allowed_classifications:
        return []

    rows = (
        Document.query.with_entities(Document.id)
        .filter(
            Document.id.in_(base_ids),
            Document.is_deleted.is_(False),
            Document.ai_indexable.is_(True),
            Document.current_version_id.isnot(None),
            Document.classification.in_(allowed_classifications),
        )
        .all()
    )
    return [row[0] for row in rows]


def mask_secrets(text: str, extra_patterns: Optional[Iterable[str]] = None) -> str:
    """Redact sensitive credential/secret values from text before chunk storage or LLM prompt."""
    if not text:
        return text

    patterns = list(DEFAULT_SECRET_PATTERNS)
    if extra_patterns:
        patterns.extend(extra_patterns)

    masked = text
    for pattern in patterns:
        try:
            regex = re.compile(pattern)
            if regex.groups >= 2:
                masked = regex.sub(r'\1[DISEMBUNYIKAN]', masked)
            elif regex.groups == 1:
                masked = regex.sub(r'\1[DISEMBUNYIKAN]', masked)
            else:
                masked = regex.sub('[DISEMBUNYIKAN]', masked)
        except re.error:
            continue

    return masked
