"""Storage abstraction. LocalStorage today; S3Storage later without API change."""

from typing import Protocol


class StorageError(Exception):
    """Raised on read/delete of missing keys, permission issues, etc."""


class Storage(Protocol):
    async def save(self, key: str, data: bytes) -> str:
        """Persist bytes under a logical key; return a storage path
        (opaque to callers — pass it back to read/delete)."""
        ...

    async def read(self, storage_path: str) -> bytes:
        ...

    async def delete(self, storage_path: str) -> None:
        ...
