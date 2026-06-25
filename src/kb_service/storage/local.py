"""LocalStorage: writes files under a root directory, sharded by content-hash
prefix to avoid single-directory bloat.
"""

import hashlib
from pathlib import Path

from kb_service.storage.base import StorageError


class LocalStorage:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, storage_path: str) -> Path:
        # storage_path 形如 "ab/abcdef..." — 防穿越
        p = (self.root / storage_path).resolve()
        if not str(p).startswith(str(self.root.resolve())):
            raise StorageError(f"path escapes storage root: {storage_path}")
        return p

    async def save(self, key: str, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        shard = digest[:2]
        filename = digest
        storage_path = f"{shard}/{filename}"
        target = self._resolve(storage_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(data)
        return storage_path

    async def read(self, storage_path: str) -> bytes:
        p = self._resolve(storage_path)
        if not p.exists():
            raise StorageError(f"not found: {storage_path}")
        return p.read_bytes()

    async def delete(self, storage_path: str) -> None:
        p = self._resolve(storage_path)
        if p.exists():
            p.unlink()
