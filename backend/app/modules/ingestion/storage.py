"""Document storage abstraction and local filesystem implementation."""

from pathlib import Path
from typing import Protocol


class DocumentStorage(Protocol):
    """Abstract storage interface for raw uploaded contract documents."""

    def save(self, storage_key: str, content: bytes) -> None:
        """Persist raw document bytes under a canonical storage key."""
        ...

    def read(self, storage_key: str) -> bytes:
        """Read raw document bytes for a canonical storage key."""
        ...

    def delete(self, storage_key: str) -> None:
        """Delete a stored document if it exists (used for rollback cleanup)."""
        ...


class LocalDocumentStorage:
    """Local filesystem storage with strict root-directory containment."""

    def __init__(self, root_dir: Path) -> None:
        self._root = root_dir.resolve()

    def _resolve_safe_path(self, storage_key: str) -> Path:
        candidate = (self._root / storage_key).resolve()
        if not candidate.is_relative_to(self._root):
            raise ValueError("Invalid storage key outside configured storage root")
        return candidate

    def save(self, storage_key: str, content: bytes) -> None:
        """Write document bytes to `<root>/<storage_key>` safely."""
        target = self._resolve_safe_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    def read(self, storage_key: str) -> bytes:
        """Read document bytes from `<root>/<storage_key>`."""
        target = self._resolve_safe_path(storage_key)
        return target.read_bytes()

    def delete(self, storage_key: str) -> None:
        """Remove file if present without failing if already absent."""
        target = self._resolve_safe_path(storage_key)
        if target.exists():
            target.unlink()
