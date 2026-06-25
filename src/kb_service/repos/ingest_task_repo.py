"""IngestTask data-access layer."""
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.models import IngestTask


def _now() -> datetime:
    return datetime.now(UTC)


class IngestTaskRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, *, document_id: UUID, stage: str = "parsing") -> IngestTask:
        task = IngestTask(
            document_id=document_id,
            stage=stage,
            progress=0,
            started_at=_now(),
        )
        self.session.add(task)
        await self.session.flush()
        return task

    async def mark_stage(self, task_id: UUID, *, stage: str, progress: int) -> None:
        await self.session.execute(
            sa_update(IngestTask)
            .where(IngestTask.id == task_id)
            .values(stage=stage, progress=progress)
        )

    async def mark_done(self, task_id: UUID) -> None:
        await self.session.execute(
            sa_update(IngestTask)
            .where(IngestTask.id == task_id)
            .values(stage="done", progress=100, finished_at=_now())
        )

    async def mark_failed(self, task_id: UUID, *, error: str) -> None:
        await self.session.execute(
            sa_update(IngestTask)
            .where(IngestTask.id == task_id)
            .values(stage="failed", error=error, finished_at=_now())
        )
