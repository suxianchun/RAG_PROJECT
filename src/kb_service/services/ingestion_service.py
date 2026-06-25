"""Ingestion pipeline: parse → chunk → bulk_insert.

Receives a doc_id (not bytes) so the same entrypoint serves both the sync
HTTP path (Phase 3) and the future arq worker (Phase 7).

Failure semantics (spec §5.2): downstream errors are caught and persisted
as document.parser_status=failed + parser_error; the function does NOT
raise. Caller checks IngestionResult.status.
"""
import asyncio
import traceback
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.chunking.factory import build_chunker
from kb_service.parsing.router import ParserRouter
from kb_service.repos.chunk_repo import ChunkRepo
from kb_service.repos.document_repo import DocumentRepo
from kb_service.repos.ingest_task_repo import IngestTaskRepo
from kb_service.repos.kb_repo import KbRepo
from kb_service.services.config_resolver import resolve_chunking_config
from kb_service.storage.base import Storage


@dataclass
class IngestionResult:
    status: str  # "chunked" | "failed"
    chunks_count: int = 0
    error: str | None = None


class IngestionService:
    def __init__(
        self,
        *,
        session: AsyncSession,
        storage: Storage,
        parser_router: ParserRouter,
        doc_repo: DocumentRepo,
        kb_repo: KbRepo,
        chunk_repo: ChunkRepo,
        task_repo: IngestTaskRepo,
        system_default_config: dict[str, Any],
    ) -> None:
        self._session = session
        self._storage = storage
        self._router = parser_router
        self._docs = doc_repo
        self._kbs = kb_repo
        self._chunks = chunk_repo
        self._tasks = task_repo
        self._system_default = system_default_config

    async def ingest(self, doc_id: UUID) -> IngestionResult:
        doc = await self._docs.get(doc_id)
        if doc is None:
            return IngestionResult(status="failed", error=f"document not found: {doc_id}")
        kb = await self._kbs.get(doc.kb_id)

        task = await self._tasks.create(document_id=doc_id, stage="parsing")
        await self._session.commit()

        try:
            # 1. 解析（CPU/IO 密集，丢线程池）
            original_bytes = await self._storage.read(doc.storage_path)
            parser = self._router.get_parser(doc.mime_type)
            result = await asyncio.to_thread(
                parser.parse, original_bytes, filename=doc.original_filename, mime_type=doc.mime_type
            )
            # 2. 存档 parsed md
            parsed_md_path = await self._storage.save(
                f"{doc.id}.md", result.markdown.encode("utf-8")
            )
            await self._docs.update_status(
                doc_id,
                parser_status="parsing",
                parser=result.parser,
                parsed_markdown_path=parsed_md_path,
            )
            await self._tasks.mark_stage(task.id, stage="chunking", progress=30)
            await self._session.commit()

            # 3. 解析 ChunkingConfig
            kb_default = kb.default_chunking_config if kb else None
            cfg = resolve_chunking_config(
                doc.chunking_config_override, kb_default, self._system_default
            )
            chunker = self._build_chunker(cfg)

            # 4. 切分
            chunks = chunker.chunk(result.markdown, source_mime=doc.mime_type)

            # 5. 批量入库
            await self._tasks.mark_stage(task.id, stage="indexing", progress=60)
            count = await self._chunks.bulk_insert(
                document_id=doc_id, kb_id=doc.kb_id, chunks=chunks
            )
            await self._docs.update_status(doc_id, parser_status="chunked")
            await self._tasks.mark_done(task.id)
            await self._session.commit()

            return IngestionResult(status="chunked", chunks_count=count)

        except Exception as exc:
            # 失败：写回 failed 状态，commit 保证落库（不 raise）
            err = traceback.format_exc()
            await self._docs.update_status(
                doc_id, parser_status="failed", parser_error=err
            )
            await self._tasks.mark_failed(task.id, error=err)
            await self._session.commit()
            return IngestionResult(status="failed", error=str(exc))

    # overrideable seam for tests
    def _build_chunker(self, cfg):
        return build_chunker(cfg)
