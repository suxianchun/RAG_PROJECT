"""Pytest fixtures using testcontainers for a real PostgreSQL+pgvector instance.

The same factory pattern is used by integration tests via ``db_session`` and by
HTTP-level tests via ``client``.
"""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from testcontainers.postgres import PostgresContainer

from kb_service.main import create_app
from kb_service.models import Base
from kb_service.settings import Settings


@pytest.fixture(scope="session")
def pg_container():
    with PostgresContainer("pgvector/pgvector:pg16", driver="asyncpg") as pg:
        yield pg


@pytest.fixture(scope="session")
def settings(pg_container) -> Settings:
    return Settings(
        database_url=pg_container.get_connection_url(driver="asyncpg"),
        valkey_url="valkey://localhost:6380/0",
    )


@pytest_asyncio.fixture
async def engine(settings):
    # NullPool avoids "Future attached to a different loop" issues when
    # engine lifecycle is shorter than the underlying connection objects.
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(engine) -> async_sessionmaker[AsyncSession]:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        await s.execute(
            text(
                "TRUNCATE knowledge_base, document, chunk, ingest_task, "
                "model_provider, prompt_template, audit_log RESTART IDENTITY CASCADE"
            )
        )
        await s.commit()
    return factory


@pytest_asyncio.fixture
async def db_session(session_factory) -> AsyncSession:
    async with session_factory() as s:
        yield s


@pytest_asyncio.fixture
async def client(session_factory, settings, tmp_path):
    """HTTP client backed by real testcontainers PG + tmp LocalStorage."""
    app = create_app(settings=settings, session_factory=session_factory)
    # 注入 tmp storage（Phase 3）
    from kb_service.storage.local import LocalStorage
    app.state.storage = LocalStorage(root=tmp_path)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
