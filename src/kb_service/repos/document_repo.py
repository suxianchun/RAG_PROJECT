"""Document data-access layer.

Receives plain dicts; all callers serialize Pydantic config objects before
calling. Returns ORM objects.
"""
from typing import Any
from uuid import UUID

from sqlalchemy import delete as sa_delete, func, select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.models import Chunk, Document


class DocumentRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        kb_id: UUID,
        original_filename: str,
        storage_path: str,
        mime_type: str,
        size_bytes: int,
        content_hash: str,
        metadata: dict[str, Any] | None = None,
    ) -> Document:
        doc = Document(
            kb_id=kb_id,
            original_filename=original_filename,
            storage_path=storage_path,
            mime_type=mime_type,
            size_bytes=size_bytes,
            content_hash=content_hash,
            parser_status="pending",
            metadata_=metadata or {},
        )
        self.session.add(doc)
        await self.session.flush()
        return doc

    async def get(self, doc_id: UUID) -> Document | None:
        result = await self.session.execute(select(Document).where(Document.id == doc_id))
        return result.scalar_one_or_none()

    async def get_by_hash(self, kb_id: UUID, content_hash: str) -> Document | None:
        result = await self.session.execute(
            select(Document).where(
                Document.kb_id == kb_id,
                Document.content_hash == content_hash,
            )
        )
        return result.scalar_one_or_none()

    async def update_status(
        self,
        doc_id: UUID,
        *,
        parser_status: str,
        parser: str | None = None,
        parsed_markdown_path: str | None = None,
        parser_error: str | None = None,
    ) -> None:
        values: dict[str, Any] = {"parser_status": parser_status}
        if parser is not None:
            values["parser"] = parser
        if parsed_markdown_path is not None:
            values["parsed_markdown_path"] = parsed_markdown_path
        if parser_error is not None:
            values["parser_error"] = parser_error
        await self.session.execute(sa_update(Document).where(Document.id == doc_id).values(**values))

    async def list_by_kb(
        self, kb_id: UUID, limit: int = 20, offset: int = 0
    ) -> tuple[list[tuple[Document, int]], int]:
        """Return (items_with_chunk_count, total)."""
        chunk_count = (
            select(func.count(Chunk.id))
            .where(Chunk.document_id == Document.id)
            .correlate(Document)
            .scalar_subquery()
        )
        items_q = (
            select(Document, chunk_count.label("chunks_count"))
            .where(Document.kb_id == kb_id)
            .order_by(Document.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        items = (await self.session.execute(items_q)).all()
        total_q = select(func.count(Document.id)).where(Document.kb_id == kb_id)
        total = (await self.session.execute(total_q)).scalar_one()
        return items, total

    async def get_storage_paths(self, doc_id: UUID) -> tuple[str | None, str | None]:
        """Return (storage_path, parsed_markdown_path) for cleanup."""
        doc = await self.get(doc_id)
        if doc is None:
            return None, None
        return doc.storage_path, doc.parsed_markdown_path
