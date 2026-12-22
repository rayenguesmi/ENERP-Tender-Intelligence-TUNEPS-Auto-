from abc import ABC, abstractmethod

from app.models import CollectionRun


class CollectorBlockedError(RuntimeError):
    """Raised when the external source blocks access (HTTP 403/429 or CAPTCHA)."""


class CollectorUnexpectedPayloadError(RuntimeError):
    """Raised when the external source returns malformed JSON or an unexpected schema."""


class BaseCollector(ABC):
    """Abstract interface for external procurement collectors."""

    source_name: str

    @abstractmethod
    def collect(self, *, initiated_by_user_id: str | None = None) -> CollectionRun:
        """Execute a collection run and return the finalized CollectionRun."""
