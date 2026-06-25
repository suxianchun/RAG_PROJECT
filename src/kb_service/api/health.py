"""Health endpoints.

- ``/healthz`` — liveness; process alive.
- ``/readyz``  — readiness; postgres reachable. Does NOT ping model providers
  to avoid cascading failure when external APIs are down.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.api.deps import get_session

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz():
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(session: AsyncSession = Depends(get_session)):
    checks: dict[str, str] = {}
    overall = "ok"
    try:
        await session.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception:
        checks["postgres"] = "fail"
        overall = "fail"
    # Valkey check added in Phase 3 alongside arq
    return {"status": overall, "checks": checks}
