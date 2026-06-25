"""Chunk data-access layer."""
from uuid import UUID

from sqlalchemy import delete as sa_delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.chunking.base import Chunk as ChunkData
from kb_service.models import Chunk


class ChunkRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def bulk_insert(
        self, *, document_id: UUID, kb_id: UUID, chunks: list[ChunkData]
    ) -> int:
        """Insert all chunks; return count inserted."""
        if not chunks:
            return 0
        rows = [
            {
                "document_id": document_id,
                "kb_id": kb_id,
                "ordinal": c.ordinal,
                "content": c.content,
                "token_count": c.token_count,
                "section_path": c.section_path,
                "metadata_": c.metadata or {},
            }
            for c in chunks
        ]
        await self.session.execute(insert(Chunk).values(rows))
        return len(rows)

    async def count_by_document(self, document_id: UUID) -> int:
        result = await self.session.execute(
            select(func.count(Chunk.id)).where(Chunk.document_id == document_id)
        )
        return result.scalar_one()

    async def delete_by_document(self, document_id: UUID) -> int:
        result = await self.session.execute(
            sa_delete(Chunk).where(Chunk.document_id == document_id)
        )
        return result.rowcount
