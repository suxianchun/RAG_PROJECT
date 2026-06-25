"""Document upload orchestration (HTTP-layer boundary).

Steps:
  1. verify KB exists
  2. compute sha256, check (kb_id, hash) duplicate — short-circuit if hit
  3. Storage.save() the raw bytes
  4. INSERT document (status=pending)
  5. commit (so document row survives downstream failures)
  6. call IngestionService.ingest(doc_id)
  7. assemble UploadResponse

Boundary errors (KbNotFound, mime not allowed, file too large) are raised
and mapped to 4xx in api.errors. Downstream errors are caught inside
IngestionService and surface as status=failed with HTTP 200.
"""
import hashlib
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.repos.chunk_repo import ChunkRepo
from kb_service.repos.document_repo import DocumentRepo
from kb_service.repos.kb_repo import KbRepo
from kb_service.services.ingestion_service import IngestionResult, IngestionService
from kb_service.storage.base import Storage


class KbNotFoundError(Exception):
    """Raised when uploading to a non-existent KB. Mapped to 404."""

    def __init__(self, kb_id: str) -> None:
        super().__init__(f"knowledge base not found: {kb_id}")
        self.kb_id = kb_id


@dataclass
class UploadResult:
    document_id: UUID
    status: str
    is_duplicate: bool
    chunks_created: int
    error: str | None


class DocumentService:
    def __init__(
        self,
        *,
        session: AsyncSession,
        storage: Storage,
        doc_repo: DocumentRepo,
        kb_repo: KbRepo,
        chunk_repo: ChunkRepo,
        ingestion: IngestionService,
    ) -> None:
        self._session = session
        self._storage = storage
        self._docs = doc_repo
        self._kbs = kb_repo
        self._chunks = chunk_repo
        self._ingestion = ingestion

    async def upload(
        self,
        *,
        kb_id: UUID,
        filename: str,
        content: bytes,
        mime_type: str,
        metadata: dict[str, Any] | None,
    ) -> UploadResult:
        kb = await self._kbs.get(kb_id)
        if kb is None:
            raise KbNotFoundError(str(kb_id))

        content_hash = hashlib.sha256(content).hexdigest()

        # 查重短路
        existing = await self._docs.get_by_hash(kb_id, content_hash)
        if existing is not None:
            chunks_count = await self._chunks.count_by_document(existing.id)
            return UploadResult(
                document_id=existing.id,
                status=existing.parser_status,
                is_duplicate=True,
                chunks_created=chunks_count,
                error=existing.parser_error,
            )

        # 落盘 + 写 doc 行 + commit
        storage_path = await self._storage.save(filename, content)
        doc = await self._docs.create(
            kb_id=kb_id,
            original_filename=filename,
            storage_path=storage_path,
            mime_type=mime_type,
            size_bytes=len(content),
            content_hash=content_hash,
            metadata=metadata or {},
        )
        await self._session.commit()

        # 调 ingestion pipeline（失败在内部已捕获，状态落库）
        result: IngestionResult = await self._ingestion.ingest(doc.id)

        return UploadResult(
            document_id=doc.id,
            status=result.status,
            is_duplicate=False,
            chunks_created=result.chunks_count,
            error=result.error,
        )

    async def get(self, doc_id: UUID):
        doc = await self._docs.get(doc_id)
        if doc is None:
            return None
        chunks_count = await self._chunks.count_by_document(doc.id)
        return doc, chunks_count

    async def list_by_kb(self, kb_id: UUID, limit: int, offset: int):
        return await self._docs.list_by_kb(kb_id, limit=limit, offset=offset)

    async def delete(self, doc_id: UUID) -> bool:
        """Delete document + chunks (CASCADE) + storage files. Idempotent."""
        storage_path, parsed_md_path = await self._docs.get_storage_paths(doc_id)
        if storage_path is None:
            return False
        # 删 DB 行（级联删 chunks）
        from sqlalchemy import delete as sa_delete
        from kb_service.models import Document
        await self._session.execute(sa_delete(Document).where(Document.id == doc_id))
        await self._session.commit()
        # best-effort 删文件
        for p in (storage_path, parsed_md_path):
            if p:
                try:
                    await self._storage.delete(p)
                except Exception:
                    pass
        return True
