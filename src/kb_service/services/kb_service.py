"""KB service layer. Holds business rules; doesn't touch HTTP."""
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.repos.kb_repo import KbRepo
from kb_service.schemas.kb import KnowledgeBaseCreate, KnowledgeBaseUpdate


class KbNotFound(Exception):
    """Raised when a KB lookup misses. Mapped to 404 by api.errors."""

    def __init__(self, kb_id: str) -> None:
        super().__init__(f"knowledge base not found: {kb_id}")
        self.kb_id = kb_id


class KbService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = KbRepo(session)

    async def create(self, data: KnowledgeBaseCreate):
        return await self.repo.create(data)

    async def get(self, kb_id: UUID):
        kb = await self.repo.get(kb_id)
        if kb is None:
            raise KbNotFound(str(kb_id))
        return kb

    async def list(self, limit: int = 50, offset: int = 0):
        return await self.repo.list(limit=limit, offset=offset)

    async def update(self, kb_id: UUID, data: KnowledgeBaseUpdate):
        payload: dict[str, Any] = data.model_dump(exclude_unset=True)
        if not payload:
            return await self.get(kb_id)
        kb = await self.repo.update(kb_id, payload)
        if kb is None:
            raise KbNotFound(str(kb_id))
        return kb

    async def delete(self, kb_id: UUID) -> bool:
        ok = await self.repo.delete(kb_id)
        if not ok:
            raise KbNotFound(str(kb_id))
        return True
