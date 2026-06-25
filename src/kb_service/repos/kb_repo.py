"""KB data-access layer.

Receives already-validated pydantic objects; serializes to plain dicts using
``model_dump(mode="json")`` so nested config objects become JSON-compatible
dicts before landing in JSONB columns.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import delete as sa_delete, select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.models import KnowledgeBase

_CONFIG_FIELDS = ("default_chunking_config", "default_search_config", "default_rag_config")


def _serialize(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize nested config objects to JSON-compatible dicts."""
    out = dict(payload)
    for cfg_field in _CONFIG_FIELDS:
        if cfg_field in out and out[cfg_field] is not None and hasattr(out[cfg_field], "model_dump"):
            out[cfg_field] = out[cfg_field].model_dump(mode="json")
    return out


class KbRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, data) -> KnowledgeBase:
        payload = _serialize(data.model_dump(exclude_unset=True))
        for cfg_field in _CONFIG_FIELDS:
            payload.setdefault(cfg_field, {})
        kb = KnowledgeBase(**payload)
        self.session.add(kb)
        await self.session.commit()
        await self.session.refresh(kb)
        return kb

    async def get(self, kb_id: UUID) -> KnowledgeBase | None:
        result = await self.session.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))
        return result.scalar_one_or_none()

    async def list(self, limit: int = 50, offset: int = 0) -> list[KnowledgeBase]:
        result = await self.session.execute(
            select(KnowledgeBase).order_by(KnowledgeBase.created_at.desc()).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def update(self, kb_id: UUID, payload: dict[str, Any]) -> KnowledgeBase | None:
        payload = _serialize(payload)
        await self.session.execute(
            sa_update(KnowledgeBase).where(KnowledgeBase.id == kb_id).values(**payload)
        )
        await self.session.commit()
        return await self.get(kb_id)

    async def delete(self, kb_id: UUID) -> bool:
        result = await self.session.execute(sa_delete(KnowledgeBase).where(KnowledgeBase.id == kb_id))
        await self.session.commit()
        return result.rowcount > 0
