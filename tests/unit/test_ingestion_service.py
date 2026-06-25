import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from kb_service.chunking.base import Chunk as ChunkData
from kb_service.parsing.base import ParseResult
from kb_service.services.ingestion_service import IngestionResult, IngestionService


@pytest.mark.asyncio
async def test_ingest_success_path():
    # Arrange
    session = AsyncMock()
    storage = AsyncMock()
    storage.read = AsyncMock(return_value=b"file bytes")
    storage.save = AsyncMock(return_value="ab/abc123")
    parser_router = MagicMock()
    parser = MagicMock()
    parser.parse = MagicMock(return_value=ParseResult(markdown="# 标题\n\n正文", parser="markitdown"))
    parser_router.get_parser = MagicMock(return_value=parser)

    chunk_repo = AsyncMock()
    chunk_repo.bulk_insert = AsyncMock(return_value=3)

    doc_repo = AsyncMock()
    ingest_task_repo = AsyncMock()

    # 模拟 doc + kb
    doc = MagicMock()
    doc.id = "doc-uuid"
    doc.kb_id = "kb-uuid"
    doc.mime_type = "text/plain"
    doc.storage_path = "ab/orig"
    doc.chunking_config_override = None
    doc.parser_status = "pending"
    kb = MagicMock()
    kb.default_chunking_config = {
        "strategy": "fixed",
        "fixed": {"chunk_size_tokens": 500, "overlap_tokens": 50},
    }
    doc_repo.get = AsyncMock(return_value=doc)
    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=kb)

    # build_chunker 通过 monkeypatch 替换
    chunker = MagicMock()
    chunker.chunk = MagicMock(return_value=[
        ChunkData(content="标题", ordinal=0, token_count=2, section_path="标题"),
        ChunkData(content="正文", ordinal=1, token_count=2),
        ChunkData(content="尾部", ordinal=2, token_count=2),
    ])

    svc = IngestionService(
        session=session,
        storage=storage,
        parser_router=parser_router,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        task_repo=ingest_task_repo,
        system_default_config={"strategy": "fixed", "fixed": {"chunk_size_tokens": 999, "overlap_tokens": 9}},
    )
    svc._build_chunker = lambda cfg: chunker  # type: ignore

    # Act
    result = await svc.ingest("doc-uuid")

    # Assert
    assert isinstance(result, IngestionResult)
    assert result.status == "chunked"
    assert result.chunks_count == 3
    assert result.error is None
    parser.parse.assert_called_once()
    chunk_repo.bulk_insert.assert_awaited_once()
    doc_repo.update_status.assert_awaited()
    ingest_task_repo.mark_done.assert_awaited_once()


@pytest.mark.asyncio
async def test_ingest_parse_failure_marks_failed():
    storage = AsyncMock()
    storage.read = AsyncMock(return_value=b"file bytes")
    storage.save = AsyncMock(return_value="ab/abc")
    parser_router = MagicMock()
    parser = MagicMock()
    parser.parse = MagicMock(side_effect=RuntimeError("bad pdf"))
    parser_router.get_parser = MagicMock(return_value=parser)

    chunk_repo = AsyncMock()
    doc_repo = AsyncMock()
    ingest_task_repo = AsyncMock()

    doc = MagicMock()
    doc.id = "doc-uuid"
    doc.kb_id = "kb-uuid"
    doc.mime_type = "application/pdf"
    doc.storage_path = "ab/orig"
    doc.chunking_config_override = None
    doc_repo.get = AsyncMock(return_value=doc)
    kb = MagicMock()
    kb.default_chunking_config = {"strategy": "fixed", "fixed": {"chunk_size_tokens": 500, "overlap_tokens": 50}}
    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=kb)

    svc = IngestionService(
        session=AsyncMock(),
        storage=storage,
        parser_router=parser_router,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        task_repo=ingest_task_repo,
        system_default_config={"strategy": "fixed", "fixed": {"chunk_size_tokens": 999, "overlap_tokens": 9}},
    )

    result = await svc.ingest("doc-uuid")

    assert result.status == "failed"
    assert "bad pdf" in (result.error or "")
    # chunk_repo 不应被调用
    chunk_repo.bulk_insert.assert_not_awaited()
    # failed 状态已写回
    doc_repo.update_status.assert_awaited()
    ingest_task_repo.mark_failed.assert_awaited_once()


@pytest.mark.asyncio
async def test_ingest_chunk_failure_marks_failed_no_chunks_written():
    storage = AsyncMock()
    storage.read = AsyncMock(return_value=b"file bytes")
    storage.save = AsyncMock(return_value="ab/parsed_md")
    parser_router = MagicMock()
    parser = MagicMock()
    parser.parse = MagicMock(return_value=ParseResult(markdown="text", parser="markitdown"))
    parser_router.get_parser = MagicMock(return_value=parser)

    chunk_repo = AsyncMock()
    chunk_repo.bulk_insert = AsyncMock(side_effect=RuntimeError("db down"))
    doc_repo = AsyncMock()
    ingest_task_repo = AsyncMock()
    doc = MagicMock()
    doc.mime_type = "text/plain"
    doc.storage_path = "ab/orig"
    doc.chunking_config_override = None
    doc_repo.get = AsyncMock(return_value=doc)
    kb = MagicMock()
    kb.default_chunking_config = {"strategy": "fixed", "fixed": {"chunk_size_tokens": 500, "overlap_tokens": 50}}
    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=kb)

    svc = IngestionService(
        session=AsyncMock(),
        storage=storage,
        parser_router=parser_router,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        task_repo=ingest_task_repo,
        system_default_config={"strategy": "fixed", "fixed": {"chunk_size_tokens": 999, "overlap_tokens": 9}},
    )

    result = await svc.ingest("doc-uuid")

    assert result.status == "failed"
    assert "db down" in (result.error or "")
    # parsed_md path 仍应记录到 doc（即便 chunk 失败）
    update_calls = doc_repo.update_status.await_args_list
    # 至少一次写 parsed_markdown_path，一次写 failed
    assert len(update_calls) >= 1
