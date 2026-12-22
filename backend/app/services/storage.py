import re
import uuid
from pathlib import Path, PurePosixPath
from typing import Protocol

from app.core.config import settings

_SAFE_CHAR_RE = re.compile(r"[^A-Za-z0-9._-]+")


class StorageSecurityError(ValueError):
    """Raised when a storage path or key violates path traversal boundaries."""


class DocumentStorageBackend(Protocol):
    """Storage abstraction allowing local disk storage to be swapped for S3 later."""

    backend_name: str

    def save_bytes(self, storage_key: str, data: bytes) -> str:
        """Persist document bytes and return the canonical storage key."""
        ...

    def read_bytes(self, storage_key: str) -> bytes:
        """Read document bytes by storage key."""
        ...

    def resolve_local_path(self, storage_key: str) -> Path | None:
        """Return local filesystem path if backed by local disk, else None."""
        ...

    def delete(self, storage_key: str) -> None:
        """Remove stored object if it exists."""
        ...

    def exists(self, storage_key: str) -> bool:
        """Check whether object exists in storage."""
        ...


def build_safe_storage_key(
    tender_id: uuid.UUID, original_filename: str
) -> tuple[str, str]:
    """Sanitize a client filename and generate a collision-free relative key."""
    raw_name = Path(original_filename.replace("\\", "/")).name
    stem = Path(raw_name).stem or "document"
    safe_stem = _SAFE_CHAR_RE.sub("_", stem).strip("._-") or "document"
    safe_stem = safe_stem[:100]
    display_name = f"{safe_stem}.pdf"
    unique_name = f"{uuid.uuid4().hex}_{display_name}"
    storage_key = f"tenders/{tender_id}/{unique_name}"
    return display_name, storage_key


class LocalFileStorage:
    """Local filesystem storage backend with strict path-traversal protection."""

    backend_name = "local"

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir.resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _safe_target(self, storage_key: str) -> Path:
        if not storage_key or "\\" in storage_key or ":" in storage_key:
            raise StorageSecurityError("Invalid storage key")
        posix = PurePosixPath(storage_key)
        if posix.is_absolute() or ".." in posix.parts:
            raise StorageSecurityError("Path traversal detected in storage key")
        candidate = (self.base_dir / Path(*posix.parts)).resolve()
        if not candidate.is_relative_to(self.base_dir) or candidate == self.base_dir:
            raise StorageSecurityError("Resolved path escapes storage root")
        return candidate

    def save_bytes(self, storage_key: str, data: bytes) -> str:
        target = self._safe_target(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return storage_key

    def read_bytes(self, storage_key: str) -> bytes:
        target = self._safe_target(storage_key)
        return target.read_bytes()

    def resolve_local_path(self, storage_key: str) -> Path | None:
        return self._safe_target(storage_key)

    def delete(self, storage_key: str) -> None:
        target = self._safe_target(storage_key)
        if target.is_file():
            target.unlink()

    def exists(self, storage_key: str) -> bool:
        target = self._safe_target(storage_key)
        return target.is_file()


def get_document_storage() -> DocumentStorageBackend:
    """Factory returning the configured document storage backend."""
    return LocalFileStorage(Path(settings.DOCUMENT_STORAGE_DIR))
