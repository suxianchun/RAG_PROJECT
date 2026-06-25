# Phase 1: 基础设施 + 配置 + KB CRUD — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 搭起项目骨架，跑通 Docker Compose 环境（Postgres+pgvector / Valkey），建立 7 张表的 schema，实现 KB 增删改查 API 与健康检查，配置体系用 Pydantic schema 校验。

**Architecture:** FastAPI (async) + SQLAlchemy 2.0 async + Alembic 迁移 + pgvector Python 绑定。目录按"职责分文件"组织：`schemas/`（Pydantic）、`models.py`（ORM）、`repos/`（数据访问）、`services/`（业务逻辑）、`api/`（路由）。测试走 testcontainers 真 PG。

**Tech Stack:** Python 3.11+ / FastAPI / SQLAlchemy 2.0 / asyncpg / Alembic / pgvector / Pydantic v2 / pytest / testcontainers / Docker Compose

**Reference Spec:** `docs/superpowers/specs/2026-06-25-knowledge-base-design.md`

---

## 文件结构（Phase 1 产出）

```
RAG_project/
├── docker-compose.yml              # Postgres+pgvector, Valkey
├── Dockerfile                      # 应用镜像（ARM64）
├── pyproject.toml                  # deps + tooling
├── alembic.ini
├── alembic/
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
│       └── 0001_initial_schema.py  # 7 张表 + 索引 + 扩展
├── config/
│   └── system.yaml                 # 系统级配置（解析路由等占位）
├── src/
│   └── kb_service/
│       ├── __init__.py
│       ├── main.py                 # FastAPI app 工厂
│       ├── settings.py             # Pydantic settings (env)
│       ├── db.py                   # AsyncEngine / session factory
│       ├── models.py               # SQLAlchemy ORM (7 表)
│       ├── schemas/
│       │   ├── __init__.py
│       │   ├── errors.py           # ErrorResponse
│       │   ├── config.py           # ChunkingConfig / SearchConfig / RagConfig
│       │   └── kb.py               # KBBase / KBCreate / KBUpdate / KBRead
│       ├── api/
│       │   ├── __init__.py
│       │   ├── deps.py             # 依赖注入 (DB session)
│       │   ├── errors.py           # 全局异常处理 → ErrorResponse
│       │   ├── health.py           # /healthz /readyz
│       │   └── kb.py               # KB CRUD
│       ├── repos/
│       │   ├── __init__.py
│       │   └── kb_repo.py
│       └── services/
│           ├── __init__.py
│           └── kb_service.py
├── tests/
│   ├── __init__.py
│   ├── conftest.py                 # fixtures: pg container, async client
│   ├── unit/
│   │   ├── __init__.py
│   │   ├── test_config_schemas.py
│   │   └── test_health.py
│   └── integration/
│       ├── __init__.py
│       └── test_kb_crud.py
└── README.md
```

**职责约束：**
- `schemas/` 只放 Pydantic（API 入参/出参）
- `models.py` 只放 SQLAlchemy ORM
- `repos/` 只做 DB 访问，不含业务规则
- `services/` 含业务规则，不直接碰 HTTP
- `api/` 含路由，依赖注入 `services/`

---

## Task 1: 项目骨架 + 依赖声明

**Files:**
- Create: `pyproject.toml`
- Create: `src/kb_service/__init__.py` (空)
- Create: `tests/__init__.py` (空)
- Create: `tests/unit/__init__.py` (空)
- Create: `tests/integration/__init__.py` (空)
- Create: `.gitignore`
- Create: `README.md`

- [ ] **Step 1: 写 `pyproject.toml`**

```toml
[project]
name = "kb-service"
version = "0.1.0"
description = "沈阳城建 AI 技术中台 - 知识检索与向量服务"
requires-python = ">=3.11"
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.32",
    "sqlalchemy[asyncio]>=2.0.36",
    "asyncpg>=0.30",
    "alembic>=1.14",
    "pgvector>=0.3.6",
    "pydantic>=2.10",
    "pydantic-settings>=2.7",
    "pyyaml>=6.0",
    "python-multipart>=0.0.20",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.3",
    "pytest-asyncio>=0.25",
    "httpx>=0.28",
    "testcontainers[postgres]>=4.8",
    "ruff>=0.8",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/kb_service"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
addopts = "-ra --strict-markers"
markers = [
    "integration: requires testcontainers postgres",
]

[tool.ruff]
line-length = 100
target-version = "py311"
```

- [ ] **Step 2: 写 `.gitignore`**

```
__pycache__/
*.pyc
*.pyo
*.egg-info/
.venv/
.env
.pytest_cache/
.ruff_cache/
*.cover
htmlcov/
dist/
build/
```

- [ ] **Step 3: 写空 `__init__.py`**

分别为 `src/kb_service/__init__.py`、`tests/__init__.py`、`tests/unit/__init__.py`、`tests/integration/__init__.py`，内容均为空。

- [ ] **Step 4: 写 `README.md`**

```markdown
# 知识检索与向量服务

沈阳城市建设学院 AI 技术中台 - 知识检索与向量服务子模块。

## 开发环境

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
docker compose up -d postgres valkey
alembic upgrade head
uvicorn kb_service.main:app --reload
```

## 运行测试

```bash
pytest
```
```

- [ ] **Step 5: 创建虚拟环境并安装依赖**

Run: `python -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"`
Expected: 安装成功，无报错。

- [ ] **Step 6: 验证可导入**

Run: `python -c "import kb_service; print('ok')"`
Expected: 输出 `ok`

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml .gitignore README.md src/ tests/
git commit -m "chore: project skeleton with deps declaration"
```

---

## Task 2: Docker Compose 环境（Postgres+pgvector / Valkey）

**Files:**
- Create: `docker-compose.yml`
- Create: `postgres/Dockerfile`（带 pgvector 扩展）

- [ ] **Step 1: 写 `docker-compose.yml`**

```yaml
services:
  postgres:
    build:
      context: ./postgres
      dockerfile: Dockerfile
    image: kb-postgres:latest
    environment:
      POSTGRES_USER: kb
      POSTGRES_PASSWORD: kb_dev_pwd
      POSTGRES_DB: kb
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U kb"]
      interval: 5s
      timeout: 3s
      retries: 10

  valkey:
    image: valkey/valkey:7-alpine
    ports:
      - "6379:6379"
    healthcheck:
      test: ["CMD", "valkey-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 10

volumes:
  pgdata:
```

- [ ] **Step 2: 写 `postgres/Dockerfile`**

```dockerfile
# ARM64/amd64 双架构支持（鲲鹏 920 + 昇腾硬件）
FROM pgvector/pgvector:pg16

# zhparser 等 PG 扩展可在此安装；Phase 1 仅需 pgvector（基础镜像已含）
# Phase 4 实施时追加：
# RUN apt-get update && apt-get install -y postgresql-16-zhparser
```

- [ ] **Step 3: 启动验证**

Run: `docker compose up -d postgres valkey`
Expected: 两个容器都 `Up (healthy)`

- [ ] **Step 4: 验证 pgvector 扩展可用**

Run:
```bash
docker compose exec postgres psql -U kb -d kb -c "CREATE EXTENSION IF NOT EXISTS vector; SELECT extname FROM pg_extension WHERE extname='vector';"
```
Expected: 输出含 `vector` 一行

- [ ] **Step 5: Commit**

```bash
git add docker-compose.yml postgres/
git commit -m "infra: docker compose with postgres+pgvector and valkey"
```

---

## Task 3: Pydantic Settings（env 加载）

**Files:**
- Create: `src/kb_service/settings.py`
- Create: `tests/unit/test_settings.py`
- Create: `.env.example`

- [ ] **Step 1: 写失败测试 `tests/unit/test_settings.py`**

```python
import os

from kb_service.settings import Settings


def test_settings_loads_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@host:5432/db")
    monkeypatch.setenv("VALKEY_URL", "valkey://localhost:6379/0")
    monkeypatch.setenv("API_KEY_DEEPSEEK", "sk-fake")

    s = Settings()

    assert str(s.database_url) == "postgresql+asyncpg://u:p@host:5432/db"
    assert str(s.valkey_url) == "valkey://localhost:6379/0"
    assert s.api_keys["deepseek"] == "sk-fake"
    assert s.app_name == "kb-service"  # 默认值


def test_settings_missing_required_raises():
    # 清空必要 env 应抛 ValidationError
    import pytest
    from pydantic import ValidationError

    # 在全新 env 里跑
    monkeypatch_env = {}
    for k in ("DATABASE_URL", "VALKEY_URL"):
        monkeypatch_env[k] = ""
    with pytest.MonkeyPatch().context() as mp:
        for k, v in monkeypatch_env.items():
            mp.delenv(k, raising=False)
        with pytest.raises(ValidationError):
            Settings()
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_settings.py -v`
Expected: FAIL（`ModuleNotFoundError: kb_service.settings`）

- [ ] **Step 3: 写 `.env.example`**

```bash
# 必填
DATABASE_URL=postgresql+asyncpg://kb:kb_dev_pwd@localhost:5432/kb
VALKEY_URL=valkey://localhost:6379/0

# 模型 API Key（按需配，前缀 API_KEY_<PROVIDER>）
API_KEY_DEEPSEEK=
API_KEY_DOUBAO=
API_KEY_KIMI=
API_KEY_ZHIPU=

# 可选
APP_NAME=kb-service
LOG_LEVEL=INFO
```

- [ ] **Step 4: 写最小实现 `src/kb_service/settings.py`**

```python
from pydantic import Field, HttpUrl, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 必填
    database_url: str = Field(...)  # 用 str 兼容 asyncpg scheme
    valkey_url: str = Field(...)

    # 可选
    app_name: str = "kb-service"
    log_level: str = "INFO"
    api_keys_reload_seconds: int = 60

    # API_KEY_<PROVIDER> 自动收集（前缀匹配）
    api_keys: dict[str, str] = Field(default_factory=dict, alias="API_KEY")

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings):
        # 默认源 + 自定义 API_KEY_* 收集器
        import os
        default_sources = super().settings_customise_sources(
            settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
        )

        def collect_api_keys() -> dict[str, str]:
            keys = {}
            for k, v in os.environ.items():
                if k.startswith("API_KEY_"):
                    provider = k[len("API_KEY_"):].lower()
                    if v:
                        keys[provider] = v
            return keys

        # 在 env 之后注入
        return default_sources[:1] + (collect_api_keys,) + default_sources[1:]


def get_settings() -> Settings:
    return Settings()
```

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/unit/test_settings.py -v`
Expected: 2 passed

- [ ] **Step 6: Commit**

```bash
git add src/kb_service/settings.py tests/unit/test_settings.py .env.example
git commit -m "feat(settings): pydantic-settings with env+api-key collection"
```

---

## Task 4: SQLAlchemy ORM 模型（7 张表）

**Files:**
- Create: `src/kb_service/models.py`

- [ ] **Step 1: 写 ORM 模型 `src/kb_service/models.py`**

```python
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class KnowledgeBase(Base):
    __tablename__ = "knowledge_base"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_chunking_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    default_search_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    default_rag_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    metadata_schema: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    documents: Mapped[list["Document"]] = relationship(back_populates="kb", cascade="all, delete-orphan")


class Document(Base):
    __tablename__ = "document"
    __table_args__ = (UniqueConstraint("kb_id", "content_hash", name="uq_document_kb_hash"),)

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    kb_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("knowledge_base.id", ondelete="CASCADE"), nullable=False, index=True
    )
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    parser: Mapped[str | None] = mapped_column(String(32), nullable=True)
    parser_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    parser_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    parsed_markdown_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    chunking_config_override: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    kb: Mapped["KnowledgeBase"] = relationship(back_populates="documents")
    chunks: Mapped[list["Chunk"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class Chunk(Base):
    __tablename__ = "chunk"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("document.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kb_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("knowledge_base.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    # tsv 与 embedding 在迁移中定义（tsv 需 PG 原生类型，Vector 来自 pgvector）
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    document: Mapped["Document"] = relationship(back_populates="chunks")


class IngestTask(Base):
    __tablename__ = "ingest_task"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("document.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ModelProvider(Base):
    __tablename__ = "model_provider"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # llm | embedding | rerank
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    api_key_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    model_name: Mapped[str] = mapped_column(Text, nullable=False)
    dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PromptTemplate(Base):
    __tablename__ = "prompt_template"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)  # rag_system | rag_user | query_rewrite
    template: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor: Mapped[str | None] = mapped_column(Text, nullable=True)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    target: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_meta: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    tokens_used: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
```

- [ ] **Step 2: 验证可导入**

Run: `python -c "from kb_service.models import Base, KnowledgeBase, Document, Chunk, IngestTask, ModelProvider, PromptTemplate, AuditLog; print(len(Base.metadata.tables))"`
Expected: 输出 `7`

- [ ] **Step 3: Commit**

```bash
git add src/kb_service/models.py
git commit -m "feat(models): sqlalchemy orm for 7 tables"
```

---

## Task 5: 数据库 engine + 异步 session 工厂

**Files:**
- Create: `src/kb_service/db.py`
- Create: `tests/conftest.py`（testcontainers PG fixture）
- Create: `tests/unit/test_db.py`

- [ ] **Step 1: 写 `src/kb_service/db.py`**

```python
from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from kb_service.settings import Settings


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url,
        echo=False,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def session_dependency(
    factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with factory() as session:
        yield session
```

- [ ] **Step 2: 写 `tests/conftest.py`（PG container + Alembic 升级 + AsyncClient）**

```python
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from testcontainers.postgres import PostgresContainer

from kb_service.main import create_app
from kb_service.models import Base
from kb_service.settings import Settings


@pytest.fixture(scope="session")
def pg_container():
    # pgvector 官方镜像；ARM64 也支持
    with PostgresContainer("pgvector/pgvector:pg16", driver="asyncpg") as pg:
        yield pg


@pytest.fixture(scope="session")
def settings(pg_container) -> Settings:
    return Settings(
        database_url=pg_container.get_connection_url(driver="asyncpg"),
        valkey_url="valkey://localhost:6379/0",  # 测试不实际连
    )


@pytest_asyncio.fixture(scope="session")
async def engine(settings):
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    # 安装 pgvector 扩展后建表
    from sqlalchemy import text
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(engine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def db_session(session_factory) -> AsyncSession:
    async with session_factory() as s:
        yield s


@pytest_asyncio.fixture
async def client(session_factory, settings):
    app = create_app(settings=settings, session_factory=session_factory)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
```

- [ ] **Step 3: 写失败测试 `tests/unit/test_db.py`**

```python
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
```

- [ ] **Step 4: 运行测试，确认失败（缺 `kb_service.main`）**

Run: `pytest tests/unit/test_db.py -v`
Expected: FAIL（ImportError: kb_service.main）

- [ ] **Step 5: 创建占位 `src/kb_service/main.py`**

```python
from fastapi import FastAPI

from kb_service.settings import Settings


def create_app(settings: Settings | None = None, session_factory=None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title=settings.app_name)
    return app
```

- [ ] **Step 6: 运行测试，确认通过**

Run: `pytest tests/unit/test_db.py -v`
Expected: 2 passed

- [ ] **Step 7: Commit**

```bash
git add src/kb_service/db.py src/kb_service/main.py tests/conftest.py tests/unit/test_db.py
git commit -m "feat(db): async engine + session factory + testcontainers fixtures"
```

---

## Task 6: Alembic 迁移初始化

**Files:**
- Create: `alembic.ini`
- Create: `alembic/env.py`
- Create: `alembic/script.py.mako`
- Create: `alembic/versions/0001_initial_schema.py`

- [ ] **Step 1: 写 `alembic.ini`**

```ini
[alembic]
script_location = alembic
prepend_sys_path = src
sqlalchemy.url =

[loggers]
keys = root,sqlalchemy,alembic

[handlers]
keys = console

[formatters]
keys = generic

[logger_root]
level = WARN
handlers = console
qualname =

[logger_sqlalchemy]
level = WARN
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
datefmt = %H:%M:%S
```

- [ ] **Step 2: 写 `alembic/env.py`**

```python
import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from kb_service.models import Base
from kb_service.settings import Settings

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 把 DATABASE_URL 注入 alembic 配置
config.set_main_option("sqlalchemy.url", Settings().database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
```

- [ ] **Step 3: 写 `alembic/script.py.mako`**

```mako
"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

revision: str = ${repr(up_revision)}
down_revision: Union[str, None] = ${repr(down_revision)}
branch_labels: Union[str, Sequence[str], None] = ${repr(branch_labels)}
depends_on: Union[str, Sequence[str], None] = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
```

- [ ] **Step 4: 写初始迁移 `alembic/versions/0001_initial_schema.py`**

```python
"""initial schema: 7 tables

Revision ID: 0001
Revises:
Create Date: 2026-06-25

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 启用 pgvector 扩展
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "knowledge_base",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("default_chunking_config", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("default_search_config", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("default_rag_config", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("metadata_schema", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "document",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("kb_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("knowledge_base.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("original_filename", sa.Text(), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("parser", sa.String(32), nullable=True),
        sa.Column("parser_status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("parser_error", sa.Text(), nullable=True),
        sa.Column("parsed_markdown_path", sa.Text(), nullable=True),
        sa.Column("chunking_config_override", postgresql.JSONB(), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("kb_id", "content_hash", name="uq_document_kb_hash"),
    )

    op.create_table(
        "chunk",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("document.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("kb_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("knowledge_base.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=True),
        sa.Column("section_path", sa.Text(), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("embedding", Vector(1024), nullable=True),
        sa.Column("tsv", postgresql.TSVECTOR(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    # HNSW 向量索引
    op.execute(
        "CREATE INDEX ix_chunk_embedding_hnsw ON chunk "
        "USING hnsw (embedding vector_cosine_ops) WITH (m=16, ef_construction=64)"
    )
    # 全文检索 GIN 索引（Phase 4 配置 zhparser 后填充 tsv）
    op.execute("CREATE INDEX ix_chunk_tsv_gin ON chunk USING gin (tsv)")
    op.execute("CREATE INDEX ix_chunk_metadata_gin ON chunk USING gin (metadata jsonb_path_ops)")

    op.create_table(
        "ingest_task",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("document.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("stage", sa.String(32), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "model_provider",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False, unique=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("api_key_ref", sa.String(128), nullable=True),
        sa.Column("model_name", sa.Text(), nullable=False),
        sa.Column("dimension", sa.Integer(), nullable=True),
        sa.Column("config", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "prompt_template",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False, unique=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("template", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("actor", sa.Text(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target", sa.Text(), nullable=True),
        sa.Column("request_meta", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("tokens_used", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    for table in ("audit_log", "prompt_template", "model_provider", "ingest_task", "chunk", "document", "knowledge_base"):
        op.drop_table(table)
```

- [ ] **Step 5: 跑迁移**

Run: `alembic upgrade head`
Expected: `Running upgrade -> 0001`，无错误

- [ ] **Step 6: 验证 7 张表都建好**

Run:
```bash
psql "postgresql://kb:kb_dev_pwd@localhost:5432/kb" -c "\dt"
```
Expected: 7 张表（`knowledge_base`, `document`, `chunk`, `ingest_task`, `model_provider`, `prompt_template`, `audit_log`）+ alembic_version

- [ ] **Step 7: 验证 HNSW 索引**

Run:
```bash
psql "postgresql://kb:kb_dev_pwd@localhost:5432/kb" -c "\di chunk"
```
Expected: 看到 `ix_chunk_embedding_hnsw`、`ix_chunk_tsv_gin`、`ix_chunk_metadata_gin`

- [ ] **Step 8: Commit**

```bash
git add alembic.ini alembic/
git commit -m "feat(db): alembic setup + initial migration with 7 tables"
```

---

## Task 7: 配置 Pydantic Schema — 切分配置

**Files:**
- Create: `src/kb_service/schemas/__init__.py` (空)
- Create: `src/kb_service/schemas/config.py`
- Create: `tests/unit/test_config_schemas.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_config_schemas.py`**

```python
import pytest
from pydantic import ValidationError

from kb_service.schemas.config import ChunkingConfig


def test_fixed_strategy_requires_fixed_field():
    with pytest.raises(ValidationError) as exc:
        ChunkingConfig(strategy="fixed")
    assert "fixed" in str(exc.value).lower()


def test_fixed_strategy_ok():
    c = ChunkingConfig(
        strategy="fixed",
        fixed={"chunk_size_tokens": 500, "overlap_tokens": 50, "split_by": "sentence"},
    )
    assert c.fixed.chunk_size_tokens == 500


def test_structural_strategy_ok():
    c = ChunkingConfig(
        strategy="structural",
        structural={
            "min_heading_level": 1,
            "max_heading_level": 4,
            "max_tokens_per_chunk": 800,
            "fallback_strategy": "fixed",
            "fallback": {"chunk_size_tokens": 500, "overlap_tokens": 50, "split_by": "token"},
        },
    )
    assert c.structural.max_heading_level == 4


def test_by_type_strategy_ok():
    c = ChunkingConfig(
        strategy="by_type",
        by_type={
            "pdf": {"strategy": "structural",
                    "structural": {"min_heading_level": 1, "max_heading_level": 4, "max_tokens_per_chunk": 800,
                                   "fallback_strategy": "fixed",
                                   "fallback": {"chunk_size_tokens": 500, "overlap_tokens": 50, "split_by": "token"}}},
        },
    )
    assert c.by_type["pdf"].strategy == "structural"


def test_invalid_strategy():
    with pytest.raises(ValidationError):
        ChunkingConfig(strategy="semantic")


def test_top_k_validation_via_search_config():
    from kb_service.schemas.config import SearchConfig
    with pytest.raises(ValidationError):
        SearchConfig(top_k=0)
    with pytest.raises(ValidationError):
        SearchConfig(top_k=101)
    ok = SearchConfig(top_k=50)
    assert ok.top_k == 50


def test_rerank_requires_provider_id_when_enabled():
    from kb_service.schemas.config import SearchConfig
    with pytest.raises(ValidationError):
        SearchConfig(rerank={"enabled": True})
    ok = SearchConfig(rerank={"enabled": True, "provider_id": "abc-123"})
    assert ok.rerank.provider_id == "abc-123"
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_config_schemas.py -v`
Expected: FAIL（ImportError）

- [ ] **Step 3: 写最小实现 `src/kb_service/schemas/config.py`**

```python
from typing import Literal
from pydantic import BaseModel, Field, model_validator


class FixedChunking(BaseModel):
    chunk_size_tokens: int = Field(ge=50, le=8000)
    overlap_tokens: int = Field(ge=0, le=2000)
    split_by: Literal["char", "sentence", "token"] = "token"


class StructuralChunking(BaseModel):
    min_heading_level: int = Field(ge=1, le=6)
    max_heading_level: int = Field(ge=1, le=6)
    max_tokens_per_chunk: int = Field(ge=100, le=8000)
    fallback_strategy: Literal["fixed"] = "fixed"
    fallback: FixedChunking


class ByTypeChunking(BaseModel):
    pdf: "ChunkingConfig | None" = None
    docx: "ChunkingConfig | None" = None
    pptx: "ChunkingConfig | None" = None
    xlsx: "ChunkingConfig | None" = None
    txt: "ChunkingConfig | None" = None

    model_config = {"extra": "forbid"}


class SlideChunking(BaseModel):
    max_slides_per_chunk: int = Field(ge=1, le=50, default=3)


class RowChunking(BaseModel):
    max_rows_per_chunk: int = Field(ge=1, le=5000, default=50)


class RerankConfig(BaseModel):
    enabled: bool = True
    provider_id: str | None = None
    candidate_multiplier: int = Field(ge=1, le=10, default=3)

    @model_validator(mode="after")
    def _check_provider(self):
        if self.enabled and not self.provider_id:
            raise ValueError("rerank.provider_id is required when rerank.enabled is true")
        return self


class ChunkingConfig(BaseModel):
    strategy: Literal["fixed", "structural", "by_type"]
    fixed: FixedChunking | None = None
    structural: StructuralChunking | None = None
    by_type: dict[str, "ChunkingConfig"] | None = None

    @model_validator(mode="after")
    def _check_consistency(self):
        if self.strategy == "fixed" and self.fixed is None:
            raise ValueError("'fixed' field is required when strategy='fixed'")
        if self.strategy == "structural" and self.structural is None:
            raise ValueError("'structural' field is required when strategy='structural'")
        if self.strategy == "by_type" and self.by_type is None:
            raise ValueError("'by_type' field is required when strategy='by_type'")
        return self


class SearchConfig(BaseModel):
    top_k: int = Field(ge=1, le=100, default=10)
    over_fetch_multiplier: int = Field(ge=1, le=20, default=5)
    rerank: RerankConfig | None = None
    fusion_algorithm: Literal["rrf", "weighted"] = "rrf"
    rrf_k: int = Field(ge=1, le=200, default=60)
    enable_vector: bool = True
    enable_bm25: bool = True
    enable_filter: bool = True


class RefusalConfig(BaseModel):
    enabled: bool = True
    min_score_threshold: float = Field(ge=0.0, le=1.0, default=0.55)
    min_top_k_score_gap: float = Field(ge=0.0, le=1.0, default=0.15)
    custom_message: str = "抱歉，知识库内未找到与您问题相关的内容。"


class QueryRewriteConfig(BaseModel):
    enabled: bool = False
    num_queries: int = Field(ge=1, le=10, default=3)
    provider_id: str | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.enabled and not self.provider_id:
            raise ValueError("query_rewrite.provider_id required when enabled")
        return self


class GenerationConfig(BaseModel):
    provider_id: str
    temperature: float = Field(ge=0.0, le=2.0, default=0.2)
    max_tokens: int = Field(ge=1, le=8192, default=1024)
    stream: bool = True


class CitationConfig(BaseModel):
    style: Literal["numbered"] = "numbered"
    enforce_validation: bool = True


class RagConfig(BaseModel):
    query_rewrite: QueryRewriteConfig = QueryRewriteConfig()
    refusal: RefusalConfig = RefusalConfig()
    generation: GenerationConfig | None = None
    prompt_template_id: str | None = None
    citation: CitationConfig = CitationConfig()


# 解决前向引用
ChunkingConfig.model_rebuild()
ByTypeChunking.model_rebuild()
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `pytest tests/unit/test_config_schemas.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add src/kb_service/schemas/__init__.py src/kb_service/schemas/config.py tests/unit/test_config_schemas.py
git commit -m "feat(schemas): chunking/search/rag config pydantic schemas with validation"
```

---

## Task 8: KB Pydantic API Schema + ErrorResponse

**Files:**
- Create: `src/kb_service/schemas/errors.py`
- Create: `src/kb_service/schemas/kb.py`

- [ ] **Step 1: 写 `src/kb_service/schemas/errors.py`**

```python
from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str | None = None
    details: dict | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail
```

- [ ] **Step 2: 写 `src/kb_service/schemas/kb.py`**

```python
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from kb_service.schemas.config import ChunkingConfig, RagConfig, SearchConfig


class KnowledgeBaseBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    metadata_schema: dict[str, Any] = Field(default_factory=dict)


class KnowledgeBaseCreate(KnowledgeBaseBase):
    default_chunking_config: ChunkingConfig | None = None
    default_search_config: SearchConfig | None = None
    default_rag_config: RagConfig | None = None


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    default_chunking_config: ChunkingConfig | None = None
    default_search_config: SearchConfig | None = None
    default_rag_config: RagConfig | None = None
    metadata_schema: dict[str, Any] | None = None


class KnowledgeBaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    default_chunking_config: dict[str, Any]
    default_search_config: dict[str, Any]
    default_rag_config: dict[str, Any]
    metadata_schema: dict[str, Any]
    created_at: datetime
    updated_at: datetime
```

- [ ] **Step 3: 验证可导入**

Run: `python -c "from kb_service.schemas.kb import KnowledgeBaseCreate, KnowledgeBaseRead, KnowledgeBaseUpdate; from kb_service.schemas.errors import ErrorResponse; print('ok')"`
Expected: 输出 `ok`

- [ ] **Step 4: Commit**

```bash
git add src/kb_service/schemas/errors.py src/kb_service/schemas/kb.py
git commit -m "feat(schemas): kb create/read/update + error response pydantic schemas"
```

---

## Task 9: KB Repository 层

**Files:**
- Create: `src/kb_service/repos/__init__.py` (空)
- Create: `src/kb_service/repos/kb_repo.py`
- Create: `tests/integration/test_kb_repo.py`

- [ ] **Step 1: 写失败测试 `tests/integration/test_kb_repo.py`**

```python
import pytest

from kb_service.repos.kb_repo import KbRepo
from kb_service.schemas.kb import KnowledgeBaseCreate


@pytest.mark.integration
@pytest.mark.asyncio
async def test_create_and_get_kb(db_session):
    repo = KbRepo(db_session)
    kb = await repo.create(KnowledgeBaseCreate(name="数学教研室", description="test"))
    fetched = await repo.get(kb.id)
    assert fetched is not None
    assert fetched.name == "数学教研室"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_list_kbs(db_session):
    repo = KbRepo(db_session)
    await repo.create(KnowledgeBaseCreate(name="KB-A"))
    await repo.create(KnowledgeBaseCreate(name="KB-B"))
    kbs = await repo.list(limit=10, offset=0)
    names = {k.name for k in kbs}
    assert {"KB-A", "KB-B"} <= names


@pytest.mark.integration
@pytest.mark.asyncio
async def test_update_kb(db_session):
    repo = KbRepo(db_session)
    kb = await repo.create(KnowledgeBaseCreate(name="原"))
    updated = await repo.update(kb.id, {"name": "改后"})
    assert updated.name == "改后"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_delete_kb(db_session):
    repo = KbRepo(db_session)
    kb = await repo.create(KnowledgeBaseCreate(name="删我"))
    await repo.delete(kb.id)
    assert await repo.get(kb.id) is None
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/integration/test_kb_repo.py -v`
Expected: FAIL（ImportError: kb_service.repos.kb_repo）

- [ ] **Step 3: 写最小实现 `src/kb_service/repos/kb_repo.py`**

```python
from typing import Any
from uuid import UUID

from sqlalchemy import delete as sa_delete, select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.models import KnowledgeBase


class KbRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, data) -> KnowledgeBase:
        # data: KnowledgeBaseCreate（避免循环导入用 duck typing）
        payload = data.model_dump(exclude_unset=True)
        # 默认配置序列化为 dict 存 jsonb
        for cfg_field in ("default_chunking_config", "default_search_config", "default_rag_config"):
            v = payload.get(cfg_field)
            if v is None:
                payload[cfg_field] = {}
            elif hasattr(v, "model_dump"):
                payload[cfg_field] = v.model_dump()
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
        for cfg_field in ("default_chunking_config", "default_search_config", "default_rag_config"):
            if cfg_field in payload and hasattr(payload[cfg_field], "model_dump"):
                payload[cfg_field] = payload[cfg_field].model_dump()
        await self.session.execute(
            sa_update(KnowledgeBase).where(KnowledgeBase.id == kb_id).values(**payload)
        )
        await self.session.commit()
        return await self.get(kb_id)

    async def delete(self, kb_id: UUID) -> bool:
        result = await self.session.execute(
            sa_delete(KnowledgeBase).where(KnowledgeBase.id == kb_id)
        )
        await self.session.commit()
        return result.rowcount > 0
```

- [ ] **Step 4: 写空 `src/kb_service/repos/__init__.py`**

空文件。

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/integration/test_kb_repo.py -v`
Expected: 4 passed

- [ ] **Step 6: Commit**

```bash
git add src/kb_service/repos/__init__.py src/kb_service/repos/kb_repo.py tests/integration/test_kb_repo.py
git commit -m "feat(repo): kb repository with create/get/list/update/delete"
```

---

## Task 10: KB Service 层 + KB CRUD API

**Files:**
- Create: `src/kb_service/services/__init__.py` (空)
- Create: `src/kb_service/services/kb_service.py`
- Create: `src/kb_service/api/__init__.py` (空)
- Create: `src/kb_service/api/deps.py`
- Create: `src/kb_service/api/kb.py`
- Create: `tests/integration/test_kb_api.py`

- [ ] **Step 1: 写失败测试 `tests/integration/test_kb_api.py`**

```python
import pytest


@pytest.mark.integration
@pytest.mark.asyncio
async def test_create_kb_via_api(client):
    resp = await client.post("/kb", json={"name": "数学教研室", "description": "数学教学"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["name"] == "数学教研室"
    assert "id" in data
    assert data["default_chunking_config"] == {}


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_kb_via_api(client):
    create = await client.post("/kb", json={"name": "KB-X"})
    kb_id = create.json()["id"]
    resp = await client.get(f"/kb/{kb_id}")
    assert resp.status_code == 200
    assert resp.json()["name"] == "KB-X"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_list_kbs_via_api(client):
    await client.post("/kb", json={"name": "L1"})
    await client.post("/kb", json={"name": "L2"})
    resp = await client.get("/kb?limit=10")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
    assert len(resp.json()) >= 2


@pytest.mark.integration
@pytest.mark.asyncio
async def test_update_kb_via_api(client):
    create = await client.post("/kb", json={"name": "U1"})
    kb_id = create.json()["id"]
    resp = await client.patch(f"/kb/{kb_id}", json={"name": "U1-modified"})
    assert resp.status_code == 200
    assert resp.json()["name"] == "U1-modified"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_delete_kb_via_api(client):
    create = await client.post("/kb", json={"name": "D1"})
    kb_id = create.json()["id"]
    resp = await client.delete(f"/kb/{kb_id}")
    assert resp.status_code == 204
    # 二次 GET 应 404
    get = await client.get(f"/kb/{kb_id}")
    assert get.status_code == 404


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_unknown_kb_returns_404(client):
    resp = await client.get("/kb/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404
    body = resp.json()
    assert "error" in body
    assert body["error"]["code"] == "not_found"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_invalid_chunking_config_returns_422(client):
    resp = await client.post("/kb", json={
        "name": "bad",
        "default_chunking_config": {"strategy": "fixed"}  # 缺 fixed 字段
    })
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/integration/test_kb_api.py -v`
Expected: FAIL（无 `/kb` 路由）

- [ ] **Step 3: 写 `src/kb_service/services/__init__.py`（空）和 `src/kb_service/services/kb_service.py`**

```python
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.repos.kb_repo import KbRepo
from kb_service.schemas.kb import KnowledgeBaseCreate, KnowledgeBaseUpdate


class KbNotFound(Exception):
    pass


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
```

- [ ] **Step 4: 写 `src/kb_service/api/__init__.py`（空）和 `src/kb_service/api/deps.py`**

```python
from typing import Annotated
from collections.abc import AsyncIterator

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


async def get_session(factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with factory() as s:
        yield s


SessionDep = Annotated[AsyncSession, Depends(get_session)]
```

> 注：`factory` 在 `create_app` 中通过 `dependency_overrides` 注入。

- [ ] **Step 5: 写 `src/kb_service/api/kb.py`**

> **注意：** 路由层**不捕获 `KbNotFound`**——统一由 Task 10 Step 6 的全局异常 handler 处理，避免重复 try/except 与错误响应不一致。

```python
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
async def update_kb(kb_id: UUID, payload: KnowledgeBaseUpdate, session: AsyncSession = Depends(get_session)):
    return await _service(session).update(kb_id, payload)


@router.delete("/{kb_id}", status_code=204)
async def delete_kb(kb_id: UUID, session: AsyncSession = Depends(get_session)):
    await _service(session).delete(kb_id)
```

- [ ] **Step 6: 写 `src/kb_service/api/errors.py`（全局异常处理）**

```python
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from kb_service.schemas.errors import ErrorDetail, ErrorResponse
from kb_service.services.kb_service import KbNotFound


def _error(code: str, message: str, status: int, details: dict[str, Any] | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=ErrorResponse(error=ErrorDetail(
            code=code,
            message=message,
            request_id=str(uuid.uuid4()),
            details=details,
        )).model_dump(),
    )


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(KbNotFound)
    async def _kb_not_found(_: Request, exc: KbNotFound):
        return _error("not_found", f"knowledge base not found: {exc}", 404)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        return _error(
            "validation_error",
            "request validation failed",
            422,
            details={"errors": exc.errors()},
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        # 不暴露内部错误细节给客户端
        return _error("internal_error", "internal server error", 500)
```

- [ ] **Step 7: 更新 `src/kb_service/main.py`，组装 app + 注入 session_factory**

```python
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kb_service.api import kb as kb_api
from kb_service.api.errors import install_exception_handlers
from kb_service.settings import Settings


def create_app(
    settings: Settings | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title=settings.app_name)

    # 默认 session_factory；测试通过 dependency_overrides 替换
    if session_factory is None:
        from kb_service.db import create_engine, create_session_factory
        engine = create_engine(settings)
        session_factory = create_session_factory(engine)

    from kb_service.api.deps import get_session

    async def _provided_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = _provided_session

    app.include_router(kb_api.router)
    install_exception_handlers(app)
    return app
```

- [ ] **Step 8: 更新 `tests/conftest.py`，把 session_factory 注入 app**

替换 `client` fixture 内的 `create_app` 调用：

```python
@pytest_asyncio.fixture
async def client(session_factory, settings):
    # 关键：把测试 session_factory 注入到 app
    app = create_app(settings=settings, session_factory=session_factory)
    # 但 deps.get_session 已被 override，确保 override 用我们注入的 factory
    from kb_service.api.deps import get_session
    from collections.abc import AsyncIterator

    async def _override() -> AsyncIterator[AsyncSession]:
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = _override
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
```

- [ ] **Step 9: 运行测试，确认通过**

Run: `pytest tests/integration/test_kb_api.py -v`
Expected: 7 passed

- [ ] **Step 10: Commit**

```bash
git add src/kb_service/services/ src/kb_service/api/ src/kb_service/main.py tests/integration/test_kb_api.py tests/conftest.py
git commit -m "feat(api): kb crud endpoints + service layer + global exception handlers"
```

---

## Task 11: 健康检查端点（/healthz /readyz）

**Files:**
- Create: `src/kb_service/api/health.py`
- Create: `tests/unit/test_health.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_health.py`**

```python
import pytest


@pytest.mark.integration
@pytest.mark.asyncio
async def test_healthz_returns_200_without_db(client):
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.integration
@pytest.mark.asyncio
async def test_readyz_returns_200_when_db_ok(client):
    resp = await client.get("/readyz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["checks"]["postgres"] == "ok"
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_health.py -v`
Expected: FAIL（无 `/healthz` 路由）

- [ ] **Step 3: 写 `src/kb_service/api/health.py`**

```python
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
    # Valkey/Redis 检查留到 Phase 3（接入 arq 时）
    return {"status": overall, "checks": checks}
```

- [ ] **Step 4: 在 `src/kb_service/main.py` 的 `create_app` 中注册路由**

修改 `create_app`，在 `app.include_router(kb_api.router)` 后追加：

```python
    from kb_service.api import health as health_api
    app.include_router(health_api.router)
```

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/unit/test_health.py -v`
Expected: 2 passed

- [ ] **Step 6: 跑全部测试**

Run: `pytest -v`
Expected: 全部通过（unit + integration）

- [ ] **Step 7: Commit**

```bash
git add src/kb_service/api/health.py src/kb_service/main.py tests/unit/test_health.py
git commit -m "feat(api): healthz and readyz endpoints"
```

---

## Task 12: 应用 Dockerfile + 启动验证

**Files:**
- Create: `Dockerfile`
- Update: `docker-compose.yml`（追加 kb-api 服务）

- [ ] **Step 1: 写 `Dockerfile`（多架构支持，基于 python:3.11-slim）**

```dockerfile
# syntax=docker/dockerfile:1.7
FROM python:3.11-slim

# ARM64 / x86_64 都支持的构建
WORKDIR /app

# 系统依赖（asyncpg / gcc 仅构建期需要）
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY src ./src
COPY alembic ./alembic
COPY alembic.ini ./
COPY config ./config

RUN pip install --no-cache-dir -e ".[dev]"

EXPOSE 8000
CMD ["uvicorn", "kb_service.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 2: 写最小 `config/system.yaml` 占位**

```yaml
# Phase 2+ 使用
parser_routing:
  default: docling
  rules: []
```

- [ ] **Step 3: 追加 `docker-compose.yml` 的 `kb-api` 服务**

在 `services:` 下追加：

```yaml
  kb-api:
    build: .
    image: kb-api:latest
    environment:
      DATABASE_URL: postgresql+asyncpg://kb:kb_dev_pwd@postgres:5432/kb
      VALKEY_URL: valkey://valkey:6379/0
      LOG_LEVEL: INFO
    ports:
      - "8000:8000"
    depends_on:
      postgres:
        condition: service_healthy
      valkey:
        condition: service_healthy
```

- [ ] **Step 4: 构建并启动**

Run: `docker compose up -d --build`
Expected: 3 个容器都 healthy（postgres / valkey / kb-api）

- [ ] **Step 5: 验证健康检查**

Run: `curl -s http://localhost:8000/healthz`
Expected: `{"status":"ok"}`

Run: `curl -s http://localhost:8000/readyz`
Expected: `{"status":"ok","checks":{"postgres":"ok"}}`

- [ ] **Step 6: 验证 OpenAPI 文档**

Run: `curl -s http://localhost:8000/openapi.json | head -20`
Expected: JSON 文档，包含 `/kb` 路径

- [ ] **Step 7: 端到端冒烟测试（手动）**

```bash
# 创建 KB
curl -s -X POST http://localhost:8000/kb \
  -H "Content-Type: application/json" \
  -d '{"name":"测试KB","description":"冒烟"}'
# 列出
curl -s http://localhost:8000/kb
```
Expected: 创建返回 201，列出能看到刚创建的

- [ ] **Step 8: Commit**

```bash
git add Dockerfile docker-compose.yml config/
git commit -m "feat(deploy): app dockerfile + compose service + smoke verified"
```

---

## Phase 1 完成标准（DoD）

- [ ] 全部 12 个 Task 提交完成
- [ ] `pytest -v` 全绿（unit + integration）
- [ ] `docker compose up` 一键拉起，`/healthz` `/readyz` `/kb` 正常
- [ ] Alembic `upgrade head` 无错误，7 张表 + HNSW + GIN 索引就位
- [ ] KB CRUD 端到端验证：创建 / 列表 / 详情 / 更新 / 删除 / 错误响应格式正确
- [ ] 配置 Pydantic 校验生效（非法 chunking_config 返回 422）

## 后续 Phase 衔接

| Phase | 依赖本 Phase 的什么 |
|---|---|
| Phase 2 解析+切分 | `models.Document/Chunk`、`config/system.yaml`、Storage 接口在本 Phase 已留位置 |
| Phase 3 入库流水线 | `ingest_task` 表、`api/deps.py` session 模式、Alembic 迁移模板 |
| Phase 4 检索 | `chunk.tsv/embedding/metadata` 字段已就位；HNSW/GIN 索引已建 |
| Phase 5 RAG | `prompt_template`/`model_provider`/`audit_log` 表已建 |
| Phase 6 Admin | KB CRUD 是首个 Admin 端点模板 |

---

## Self-Review

**1. Spec 覆盖检查：**
- §1 架构组件：FastAPI app（Task 10/11）✓；Postgres+pgvector+Valkey（Task 2）✓；7 张表（Task 4/6）✓
- §2 数据模型：全部 7 表（Task 4）✓；HNSW/GIN 索引（Task 6）✓
- §4 配置体系：4 层（请求级未覆盖，留 Phase 3/4/5）、ChunkingConfig/SearchConfig/RagConfig schema（Task 7）✓；Pydantic 校验（Task 7/8）✓；API Key env 加载（Task 3）✓
- §5 错误处理：L1 ErrorResponse + 全局异常（Task 10）✓；L2 KbNotFound（Task 10）✓；L3 重试留 Phase 3
- §5 健康检查：healthz/readyz（Task 11）✓

**Phase 1 范围内未覆盖（合理，后续 Phase 处理）：**
- 请求级配置覆盖（Phase 3+ API 层）
- tenacity 重试（Phase 3 入库流水线）
- OpenTelemetry 埋点（Phase 6）
- Prometheus /metrics 端点（Phase 6）

**2. Placeholder 扫描：**无 TBD/TODO；所有步骤都有完整代码。

**3. 类型一致性：**
- `KnowledgeBase.metadata_` 字段映射到 DB 列 `metadata`（避免与 SQLAlchemy 保留字冲突），通过 `mapped_column("metadata", ...)` ✓
- `Chunk.metadata_` 同理 ✓
- Service 层 `KbNotFound` 在 API 层通过全局 handler 捕获（Task 10 Step 6）；Task 10 Step 5 的路由层**不**再捕获 `KbNotFound`，避免重复（已修正）✓
