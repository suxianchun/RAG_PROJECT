import hashlib
from unittest.mock import AsyncMock, MagicMock

import pytest

from kb_service.services.document_service import DocumentService, KbNotFoundError


@pytest.mark.asyncio
async def test_upload_duplicate_short_circuits():
    """命中 (kb_id, content_hash) 时不调 Storage.save、不调 IngestionService。"""
    content = b"same content"
    digest = hashlib.sha256(content).hexdigest()

    doc_repo = AsyncMock()
    existing_doc = MagicMock()
    existing_doc.id = "existing-doc-id"
    existing_doc.parser_status = "chunked"
    existing_doc.parser_error = None
    doc_repo.get_by_hash = AsyncMock(return_value=existing_doc)

    chunk_repo = AsyncMock()
    chunk_repo.count_by_document = AsyncMock(return_value=42)

    storage = AsyncMock()
    ingestion = AsyncMock()

    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=MagicMock())  # KB 存在

    svc = DocumentService(
        session=AsyncMock(),
        storage=storage,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        ingestion=ingestion,
    )

    result = await svc.upload(
        kb_id="kb-uuid",
        filename="x.txt",
        content=content,
        mime_type="text/plain",
        metadata={},
    )

    assert result.is_duplicate is True
    assert result.document_id == "existing-doc-id"
    assert result.status == "chunked"
    assert result.chunks_created == 42
    storage.save.assert_not_awaited()
    ingestion.ingest.assert_not_awaited()


@pytest.mark.asyncio
async def test_upload_new_file_calls_pipeline():
    content = b"new content"
    doc_repo = AsyncMock()
    doc_repo.get_by_hash = AsyncMock(return_value=None)
    new_doc = MagicMock()
    new_doc.id = "new-doc-id"
    doc_repo.create = AsyncMock(return_value=new_doc)

    storage = AsyncMock()
    storage.save = AsyncMock(return_value="ab/abc123")
    ingestion = AsyncMock()
    ingestion.ingest = AsyncMock(return_value=MagicMock(status="chunked", chunks_count=10, error=None))

    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=MagicMock())

    svc = DocumentService(
        session=AsyncMock(),
        storage=storage,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=AsyncMock(),
        ingestion=ingestion,
    )

    result = await svc.upload(
        kb_id="kb-uuid",
        filename="x.txt",
        content=content,
        mime_type="text/plain",
        metadata={},
    )

    assert result.is_duplicate is False
    assert result.status == "chunked"
    assert result.chunks_created == 10
    storage.save.assert_awaited_once()
    ingestion.ingest.assert_awaited_once_with("new-doc-id")


@pytest.mark.asyncio
async def test_upload_unknown_kb_raises():
    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=None)

    svc = DocumentService(
        session=AsyncMock(),
        storage=AsyncMock(),
        doc_repo=AsyncMock(),
        kb_repo=kb_repo,
        chunk_repo=AsyncMock(),
        ingestion=AsyncMock(),
    )

    with pytest.raises(KbNotFoundError):
        await svc.upload(
            kb_id="missing-kb",
            filename="x.txt",
            content=b"x",
            mime_type="text/plain",
            metadata={},
        )
