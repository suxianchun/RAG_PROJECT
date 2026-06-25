import pytest

from kb_service.storage.base import StorageError
from kb_service.storage.local import LocalStorage


@pytest.mark.asyncio
async def test_local_storage_roundtrip(tmp_path):
    storage = LocalStorage(root=tmp_path)
    path = await storage.save("doc.pdf", b"hello world")
    assert await storage.read(path) == b"hello world"


@pytest.mark.asyncio
async def test_local_storage_path_uses_hash_shard(tmp_path):
    storage = LocalStorage(root=tmp_path)
    path = await storage.save("doc.pdf", b"hello world")
    # 形如 ab/abcdef123456...
    parts = path.split("/")
    assert len(parts) == 2
    assert len(parts[0]) == 2
    assert len(parts[1]) >= 32


@pytest.mark.asyncio
async def test_local_storage_save_dedup(tmp_path):
    storage = LocalStorage(root=tmp_path)
    p1 = await storage.save("a.pdf", b"same")
    p2 = await storage.save("b.pdf", b"same")
    assert p1 == p2  # 内容相同 → 路径相同


@pytest.mark.asyncio
async def test_local_storage_delete(tmp_path):
    storage = LocalStorage(root=tmp_path)
    path = await storage.save("doc.pdf", b"x")
    await storage.delete(path)
    with pytest.raises(StorageError):
        await storage.read(path)


@pytest.mark.asyncio
async def test_local_storage_read_missing_raises(tmp_path):
    storage = LocalStorage(root=tmp_path)
    with pytest.raises(StorageError):
        await storage.read("ab/missing.bin")
