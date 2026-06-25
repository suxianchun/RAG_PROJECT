import pytest
from sqlalchemy import text


@pytest.mark.asyncio
async def test_db_session_executes_query(db_session):
    result = await db_session.execute(text("SELECT 1 AS v"))
    row = result.first()
    assert row.v == 1


@pytest.mark.asyncio
async def test_pgvector_extension_installed(db_session):
    result = await db_session.execute(
        text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
    )
    rows = result.scalars().all()
    assert "vector" in rows
