"""KB CRUD routes.

Routes do NOT catch ``KbNotFound``; the global handler in ``api.errors``
maps it to 404 with the standard ErrorResponse envelope.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.api.deps import get_session
from kb_service.schemas.kb import KnowledgeBaseCreate, KnowledgeBaseRead, KnowledgeBaseUpdate
from kb_service.services.kb_service import KbService

router = APIRouter(prefix="/kb", tags=["kb"])


def _service(session: AsyncSession) -> KbService:
    return KbService(session)


@router.post("", response_model=KnowledgeBaseRead, status_code=201)
async def create_kb(payload: KnowledgeBaseCreate, session: AsyncSession = Depends(get_session)):
    return await _service(session).create(payload)


@router.get("", response_model=list[KnowledgeBaseRead])
async def list_kbs(
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    return await _service(session).list(limit=limit, offset=offset)


@router.get("/{kb_id}", response_model=KnowledgeBaseRead)
async def get_kb(kb_id: UUID, session: AsyncSession = Depends(get_session)):
    return await _service(session).get(kb_id)


@router.patch("/{kb_id}", response_model=KnowledgeBaseRead)
async def update_kb(
    kb_id: UUID, payload: KnowledgeBaseUpdate, session: AsyncSession = Depends(get_session)
):
    return await _service(session).update(kb_id, payload)


@router.delete("/{kb_id}", status_code=204)
async def delete_kb(kb_id: UUID, session: AsyncSession = Depends(get_session)):
    await _service(session).delete(kb_id)
