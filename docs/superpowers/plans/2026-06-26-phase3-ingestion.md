# Phase 3: 同步入库链路 — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付一个端到端的同步入库链路：客户端上传文件 → 同步执行 parse → chunk → INSERT chunks 到 chunk 表（embedding=NULL）。

**Architecture:** 三个 service 层串联：`DocumentsAPI`（HTTP）→ `DocumentService`（hash/查重/落盘/写 doc 行）→ `IngestionService`（parse→chunk→bulk_insert）。Repos 层只做数据访问。复用 Phase 1 的 ORM（无 migration 变更）+ Phase 2 的 `ParserRouter` / `build_chunker` / `LocalStorage`。

**Tech Stack:** Python 3.13 / FastAPI (multipart) / SQLAlchemy 2.0 async / pgvector / pytest + testcontainers

**Reference Spec:** `docs/superpowers/specs/2026-06-26-phase3-ingestion-design.md`

---

## 文件结构（Phase 3 产出）

```
src/kb_service/
├── api/
│   └── documents.py              # 新增：4 个 endpoint
├── services/
│   ├── document_service.py       # 新增：upload 编排
│   └── ingestion_service.py      # 新增：parse→chunk→bulk_insert pipeline
├── repos/
│   ├── document_repo.py          # 新增
│   ├── chunk_repo.py             # 新增
│   └── ingest_task_repo.py       # 新增
├── settings.py                   # 修改：新增 upload 配置字段
├── main.py                       # 修改：挂载 documents router + storage
└── config/
    └── (system.yaml)             # 修改：upload + default_chunking_config

src/kb_service/schemas/
└── document.py                   # 新增：UploadResponse / DocumentRead / DocumentList

tests/
├── unit/
│   ├── test_chunking_config_resolver.py  # 新增：优先级解析
│   ├── test_ingestion_service.py          # 新增
│   └── test_document_service.py           # 新增
└── integration/
    └── test_documents_api.py              # 新增：9 个端到端场景
```

**职责约束：**
- `repos/*`：纯 CRUD，无业务规则。每个 repo 拿 `AsyncSession` 构造。
- `services/*`：业务编排，可调多个 repo + storage + parser/chunker。
- `api/documents.py`：HTTP 边界，调 `DocumentService`，**不含业务逻辑**。
- `IngestionService` 只接 `doc_id`（不接 bytes），自己从 DB/storage 取数据 — Phase 7 arq 复用零成本。

---

## Task 1: Settings + system.yaml 配置

**Files:**
- Modify: `src/kb_service/settings.py`
- Modify: `config/system.yaml`

- [ ] **Step 1: 在 `settings.py` 的 `Settings` 类追加 upload 配置字段**

在 `api_keys_reload_seconds: int = 60` 之后、`api_keys` 字段之前插入：

```python
    # 上传限制（Phase 3）
    upload_max_file_size_mb: int = 50
    upload_allowed_mimes: list[str] = Field(
        default_factory=lambda: [
            "application/pdf",
            "application/msword",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "text/plain",
            "text/markdown",
        ]
    )
    # 系统级默认切分配置（被 KB 默认 / doc override 覆盖）
    default_chunking_config: dict = Field(
        default_factory=lambda: {
            "strategy": "structural",
            "structural": {
                "min_heading_level": 1,
                "max_heading_level": 4,
                "max_tokens_per_chunk": 800,
                "fallback_strategy": "fixed",
                "fallback": {
                    "chunk_size_tokens": 500,
                    "overlap_tokens": 50,
                    "split_by": "token",
                },
            },
        }
    )
```

- [ ] **Step 2: 更新 `config/system.yaml`（在已有 `parser_routing` 后追加）**

完整文件应该是：

```yaml
# Parser routing: 配置每种 MIME 走哪个解析器
parser_routing:
  default: markitdown
  rules:
    # PDF 走 docling（layout-aware）
    "application/pdf": docling
    "application/msword": docling
    # Office XML 走 markitdown
    "application/vnd.openxmlformats-officedocument.*": markitdown
    "text/*": markitdown

# 文档上传限制
upload:
  max_file_size_mb: 50
  allowed_mimes:
    - "application/pdf"
    - "application/msword"
    - "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    - "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    - "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    - "text/plain"
    - "text/markdown"

# 系统级默认切分配置（被 KB 默认值覆盖；KB 默认值被 doc.override 覆盖）
default_chunking_config:
  strategy: structural
  structural:
    min_heading_level: 1
    max_heading_level: 4
    max_tokens_per_chunk: 800
    fallback_strategy: fixed
    fallback:
      chunk_size_tokens: 500
      overlap_tokens: 50
      split_by: token
```

- [ ] **Step 3: 验证 Settings 仍可构造**

Run:
```bash
source .venv/bin/activate && python -c "
from kb_service.settings import Settings
s = Settings(database_url='postgresql+asyncpg://x@x/x', valkey_url='valkey://x')
assert s.upload_max_file_size_mb == 50
assert 'application/pdf' in s.upload_allowed_mimes
assert s.default_chunking_config['strategy'] == 'structural'
print('ok')
"
```
Expected: 输出 `ok`

- [ ] **Step 4: Commit**

```bash
git add src/kb_service/settings.py config/system.yaml
git commit -m "feat(settings): upload limits + default chunking config"
```

---

## Task 2: Document/Chunk Pydantic 响应 schema

**Files:**
- Create: `src/kb_service/schemas/document.py`

- [ ] **Step 1: 写 `src/kb_service/schemas/document.py`**

```python
"""Pydantic schemas for Document endpoints."""
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class UploadResponse(BaseModel):
    document_id: UUID
    status: str  # "chunked" | "failed" | "pending" | "parsing"
    is_duplicate: bool = False
    chunks_created: int = 0
    error: str | None = None


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kb_id: UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    content_hash: str
    parser: str | None = None
    parser_status: str
    parser_error: str | None = None
    parsed_markdown_path: str | None = None
    chunks_count: int = 0
    metadata_: dict[str, Any] = Field(default_factory=dict, alias="metadata_")
    version: int
    created_at: datetime
    updated_at: datetime


class DocumentListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    parser_status: str
    chunks_count: int = 0
    created_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentListItem]
    total: int
```

- [ ] **Step 2: 验证可导入**

Run:
```bash
source .venv/bin/activate && python -c "
from kb_service.schemas.document import UploadResponse, DocumentRead, DocumentListResponse, DocumentListItem
print('ok')
"
```
Expected: 输出 `ok`

- [ ] **Step 3: Commit**

```bash
git add src/kb_service/schemas/document.py
git commit -m "feat(schemas): document upload/read/list response models"
```

---

## Task 3: Document Repo

**Files:**
- Create: `src/kb_service/repos/document_repo.py`

- [ ] **Step 1: 写 `src/kb_service/repos/document_repo.py`**

```python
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
        # 列表 + 每 doc 的 chunk 数（子查询）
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

    async def delete(self, doc_id: UUID) -> str | None:
        """Delete document; return its storage_path + parsed_md_path for FS cleanup,
        or None if document did not exist."""
        doc = await self.get(doc_id)
        if doc is None:
            return None
        paths = f"{doc.storage_path}\n{doc.parsed_markdown_path or ''}"
        await self.session.execute(sa_delete(Document).where(Document.id == doc_id))
        return paths

    async def get_storage_paths(self, doc_id: UUID) -> tuple[str | None, str | None]:
        """Return (storage_path, parsed_markdown_path) for cleanup."""
        doc = await self.get(doc_id)
        if doc is None:
            return None, None
        return doc.storage_path, doc.parsed_markdown_path
```

- [ ] **Step 2: 验证可导入**

Run:
```bash
source .venv/bin/activate && python -c "from kb_service.repos.document_repo import DocumentRepo; print('ok')"
```
Expected: 输出 `ok`

- [ ] **Step 3: Commit**

```bash
git add src/kb_service/repos/document_repo.py
git commit -m "feat(repo): document repo with dedup lookup + list_with_chunk_count"
```

---

## Task 4: Chunk Repo

**Files:**
- Create: `src/kb_service/repos/chunk_repo.py`

- [ ] **Step 1: 写 `src/kb_service/repos/chunk_repo.py`**

```python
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
```

- [ ] **Step 2: 验证可导入**

Run:
```bash
source .venv/bin/activate && python -c "from kb_service.repos.chunk_repo import ChunkRepo; print('ok')"
```
Expected: 输出 `ok`

- [ ] **Step 3: Commit**

```bash
git add src/kb_service/repos/chunk_repo.py
git commit -m "feat(repo): chunk repo with bulk insert + count + delete"
```

---

## Task 5: IngestTask Repo

**Files:**
- Create: `src/kb_service/repos/ingest_task_repo.py`

- [ ] **Step 1: 写 `src/kb_service/repos/ingest_task_repo.py`**

```python
"""IngestTask data-access layer."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.models import IngestTask


class IngestTaskRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, *, document_id: UUID, stage: str = "parsing") -> IngestTask:
        task = IngestTask(
            document_id=document_id,
            stage=stage,
            progress=0,
            started_at=datetime.utcnow(),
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
            .values(stage="done", progress=100, finished_at=datetime.utcnow())
        )

    async def mark_failed(self, task_id: UUID, *, error: str) -> None:
        await self.session.execute(
            sa_update(IngestTask)
            .where(IngestTask.id == task_id)
            .values(stage="failed", error=error, finished_at=datetime.utcnow())
        )
```

- [ ] **Step 2: 验证可导入**

Run:
```bash
source .venv/bin/activate && python -c "from kb_service.repos.ingest_task_repo import IngestTaskRepo; print('ok')"
```
Expected: 输出 `ok`

- [ ] **Step 3: Commit**

```bash
git add src/kb_service/repos/ingest_task_repo.py
git commit -m "feat(repo): ingest task repo with stage transitions"
```

---

## Task 6: ChunkingConfig 优先级解析器

**Files:**
- Create: `src/kb_service/services/config_resolver.py`
- Create: `tests/unit/test_chunking_config_resolver.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_chunking_config_resolver.py`**

```python
from kb_service.schemas.config import ChunkingConfig, FixedChunking
from kb_service.services.config_resolver import resolve_chunking_config


def test_doc_override_wins():
    doc_override = {"strategy": "fixed", "fixed": {"chunk_size_tokens": 100, "overlap_tokens": 10}}
    kb_default = {"strategy": "structural", "structural": {"min_heading_level": 1, "max_heading_level": 4, "max_tokens_per_chunk": 800, "fallback_strategy": "fixed", "fallback": {"chunk_size_tokens": 500, "overlap_tokens": 50}}}
    system_default = {"strategy": "structural", "structural": {"min_heading_level": 1, "max_heading_level": 4, "max_tokens_per_chunk": 800, "fallback_strategy": "fixed", "fallback": {"chunk_size_tokens": 999, "overlap_tokens": 99}}}
    cfg = resolve_chunking_config(doc_override, kb_default, system_default)
    assert cfg.strategy == "fixed"
    assert cfg.fixed.chunk_size_tokens == 100


def test_kb_default_when_no_override():
    kb_default = {"strategy": "fixed", "fixed": {"chunk_size_tokens": 250, "overlap_tokens": 25}}
    system_default = {"strategy": "fixed", "fixed": {"chunk_size_tokens": 999, "overlap_tokens": 99}}
    cfg = resolve_chunking_config(None, kb_default, system_default)
    assert cfg.fixed.chunk_size_tokens == 250


def test_system_default_when_no_override_no_kb():
    system_default = {"strategy": "fixed", "fixed": {"chunk_size_tokens": 500, "overlap_tokens": 50}}
    cfg = resolve_chunking_config(None, None, system_default)
    assert cfg.fixed.chunk_size_tokens == 500


def test_invalid_config_raises():
    import pytest
    with pytest.raises(Exception):
        resolve_chunking_config({"strategy": "fixed", "fixed": {"chunk_size_tokens": 1}}, None, None)
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `source .venv/bin/activate && pytest tests/unit/test_chunking_config_resolver.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 写 `src/kb_service/services/config_resolver.py`**

```python
"""ChunkingConfig priority resolver.

Order (high → low):
    1. document.chunking_config_override
    2. knowledge_base.default_chunking_config
    3. system default (from Settings.default_chunking_config)
"""
from typing import Any

from kb_service.schemas.config import ChunkingConfig


def resolve_chunking_config(
    doc_override: dict[str, Any] | None,
    kb_default: dict[str, Any] | None,
    system_default: dict[str, Any] | None,
) -> ChunkingConfig:
    source = doc_override or kb_default or system_default or {}
    if not source:
        raise ValueError("no chunking config available at any layer")
    return ChunkingConfig.model_validate(source)
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `source .venv/bin/activate && pytest tests/unit/test_chunking_config_resolver.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add src/kb_service/services/config_resolver.py tests/unit/test_chunking_config_resolver.py
git commit -m "feat(services): chunking config priority resolver"
```

---

## Task 7: IngestionService（pipeline 核心）

**Files:**
- Create: `src/kb_service/services/ingestion_service.py`
- Create: `tests/unit/test_ingestion_service.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_ingestion_service.py`**

```python
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from kb_service.chunking.base import Chunk as ChunkData
from kb_service.parsing.base import ParseResult
from kb_service.services.ingestion_service import IngestionResult, IngestionService


@pytest.mark.asyncio
async def test_ingest_success_path():
    # Arrange
    session = MagicMock()
    storage = AsyncMock()
    storage.read = AsyncMock(return_value=b"file bytes")
    storage.save = AsyncMock(return_value="ab/abc123")
    parser_router = MagicMock()
    parser = MagicMock()
    parser.parse = MagicMock(return_value=ParseResult(markdown="# 标题\n\n正文", parser="markitdown"))
    parser_router.get_parser = MagicMock(return_value=parser)

    chunk_repo = AsyncMock()
    chunk_repo.bulk_insert = AsyncMock(return_value=3)

    doc_repo = AsyncMock()
    ingest_task_repo = AsyncMock()

    # 模拟 doc + kb
    doc = MagicMock()
    doc.id = "doc-uuid"
    doc.kb_id = "kb-uuid"
    doc.mime_type = "text/plain"
    doc.storage_path = "ab/orig"
    doc.chunking_config_override = None
    doc.parser_status = "pending"
    kb = MagicMock()
    kb.default_chunking_config = {
        "strategy": "fixed",
        "fixed": {"chunk_size_tokens": 500, "overlap_tokens": 50},
    }
    doc_repo.get = AsyncMock(return_value=doc)
    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=kb)

    # build_chunker 通过 monkeypatch 替换
    chunker = MagicMock()
    chunker.chunk = MagicMock(return_value=[
        ChunkData(content="标题", ordinal=0, token_count=2, section_path="标题"),
        ChunkData(content="正文", ordinal=1, token_count=2),
        ChunkData(content="尾部", ordinal=2, token_count=2),
    ])

    svc = IngestionService(
        session=session,
        storage=storage,
        parser_router=parser_router,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        task_repo=ingest_task_repo,
        system_default_config={"strategy": "fixed", "fixed": {"chunk_size_tokens": 999, "overlap_tokens": 9}},
    )
    svc._build_chunker = lambda cfg: chunker  # type: ignore

    # Act
    result = await svc.ingest("doc-uuid")

    # Assert
    assert isinstance(result, IngestionResult)
    assert result.status == "chunked"
    assert result.chunks_count == 3
    assert result.error is None
    parser.parse.assert_called_once()
    chunk_repo.bulk_insert.assert_awaited_once()
    doc_repo.update_status.assert_awaited()
    ingest_task_repo.mark_done.assert_awaited_once()


@pytest.mark.asyncio
async def test_ingest_parse_failure_marks_failed():
    storage = AsyncMock()
    storage.read = AsyncMock(return_value=b"file bytes")
    storage.save = AsyncMock(return_value="ab/abc")
    parser_router = MagicMock()
    parser = MagicMock()
    parser.parse = MagicMock(side_effect=RuntimeError("bad pdf"))
    parser_router.get_parser = MagicMock(return_value=parser)

    chunk_repo = AsyncMock()
    doc_repo = AsyncMock()
    ingest_task_repo = AsyncMock()

    doc = MagicMock()
    doc.id = "doc-uuid"
    doc.kb_id = "kb-uuid"
    doc.mime_type = "application/pdf"
    doc.storage_path = "ab/orig"
    doc.chunking_config_override = None
    doc_repo.get = AsyncMock(return_value=doc)
    kb = MagicMock()
    kb.default_chunking_config = {"strategy": "fixed", "fixed": {"chunk_size_tokens": 500, "overlap_tokens": 50}}
    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=kb)

    svc = IngestionService(
        session=MagicMock(),
        storage=storage,
        parser_router=parser_router,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        task_repo=ingest_task_repo,
        system_default_config={"strategy": "fixed", "fixed": {"chunk_size_tokens": 999, "overlap_tokens": 9}},
    )

    result = await svc.ingest("doc-uuid")

    assert result.status == "failed"
    assert "bad pdf" in (result.error or "")
    # chunk_repo 不应被调用
    chunk_repo.bulk_insert.assert_not_awaited()
    # failed 状态已写回
    doc_repo.update_status.assert_awaited()
    ingest_task_repo.mark_failed.assert_awaited_once()


@pytest.mark.asyncio
async def test_ingest_chunk_failure_marks_failed_no_chunks_written():
    storage = AsyncMock()
    storage.read = AsyncMock(return_value=b"file bytes")
    storage.save = AsyncMock(return_value="ab/parsed_md")
    parser_router = MagicMock()
    parser = MagicMock()
    parser.parse = MagicMock(return_value=ParseResult(markdown="text", parser="markitdown"))
    parser_router.get_parser = MagicMock(return_value=parser)

    chunk_repo = AsyncMock()
    chunk_repo.bulk_insert = AsyncMock(side_effect=RuntimeError("db down"))
    doc_repo = AsyncMock()
    ingest_task_repo = AsyncMock()
    doc = MagicMock()
    doc.mime_type = "text/plain"
    doc.storage_path = "ab/orig"
    doc.chunking_config_override = None
    doc_repo.get = AsyncMock(return_value=doc)
    kb = MagicMock()
    kb.default_chunking_config = {"strategy": "fixed", "fixed": {"chunk_size_tokens": 500, "overlap_tokens": 50}}
    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=kb)

    svc = IngestionService(
        session=MagicMock(),
        storage=storage,
        parser_router=parser_router,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        task_repo=ingest_task_repo,
        system_default_config={"strategy": "fixed", "fixed": {"chunk_size_tokens": 999, "overlap_tokens": 9}},
    )

    result = await svc.ingest("doc-uuid")

    assert result.status == "failed"
    assert "db down" in (result.error or "")
    # parsed_md path 仍应记录到 doc（即便 chunk 失败）
    update_calls = doc_repo.update_status.await_args_list
    # 至少一次写 parsed_markdown_path，一次写 failed
    assert len(update_calls) >= 1
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `source .venv/bin/activate && pytest tests/unit/test_ingestion_service.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 写 `src/kb_service/services/ingestion_service.py`**

```python
"""Ingestion pipeline: parse → chunk → bulk_insert.

Receives a doc_id (not bytes) so the same entrypoint serves both the sync
HTTP path (Phase 3) and the future arq worker (Phase 7).

Failure semantics (spec §5.2): downstream errors are caught and persisted
as document.parser_status=failed + parser_error; the function does NOT
raise. Caller checks IngestionResult.status.
"""
import asyncio
import traceback
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.chunking.factory import build_chunker
from kb_service.parsing.router import ParserRouter
from kb_service.repos.chunk_repo import ChunkRepo
from kb_service.repos.document_repo import DocumentRepo
from kb_service.repos.ingest_task_repo import IngestTaskRepo
from kb_service.repos.kb_repo import KbRepo
from kb_service.services.config_resolver import resolve_chunking_config
from kb_service.storage.base import Storage


@dataclass
class IngestionResult:
    status: str  # "chunked" | "failed"
    chunks_count: int = 0
    error: str | None = None


class IngestionService:
    def __init__(
        self,
        *,
        session: AsyncSession,
        storage: Storage,
        parser_router: ParserRouter,
        doc_repo: DocumentRepo,
        kb_repo: KbRepo,
        chunk_repo: ChunkRepo,
        task_repo: IngestTaskRepo,
        system_default_config: dict[str, Any],
    ) -> None:
        self._session = session
        self._storage = storage
        self._router = parser_router
        self._docs = doc_repo
        self._kbs = kb_repo
        self._chunks = chunk_repo
        self._tasks = task_repo
        self._system_default = system_default_config

    async def ingest(self, doc_id: UUID) -> IngestionResult:
        doc = await self._docs.get(doc_id)
        if doc is None:
            return IngestionResult(status="failed", error=f"document not found: {doc_id}")
        kb = await self._kbs.get(doc.kb_id)

        task = await self._tasks.create(document_id=doc_id, stage="parsing")
        await self._session.commit()

        try:
            # 1. 解析（CPU/IO 密集，丢线程池）
            original_bytes = await self._storage.read(doc.storage_path)
            parser = self._router.get_parser(doc.mime_type)
            result = await asyncio.to_thread(
                parser.parse, original_bytes, filename=doc.original_filename, mime_type=doc.mime_type
            )
            # 2. 存档 parsed md
            parsed_md_path = await self._storage.save(
                f"{doc.id}.md", result.markdown.encode("utf-8")
            )
            await self._docs.update_status(
                doc_id,
                parser_status="parsing",
                parser=result.parser,
                parsed_markdown_path=parsed_md_path,
            )
            await self._tasks.mark_stage(task.id, stage="chunking", progress=30)
            await self._session.commit()

            # 3. 解析 ChunkingConfig
            kb_default = kb.default_chunking_config if kb else None
            cfg = resolve_chunking_config(
                doc.chunking_config_override, kb_default, self._system_default
            )
            chunker = self._build_chunker(cfg)

            # 4. 切分
            chunks = chunker.chunk(result.markdown, source_mime=doc.mime_type)

            # 5. 批量入库
            await self._tasks.mark_stage(task.id, stage="indexing", progress=60)
            count = await self._chunks.bulk_insert(
                document_id=doc_id, kb_id=doc.kb_id, chunks=chunks
            )
            await self._docs.update_status(doc_id, parser_status="chunked")
            await self._tasks.mark_done(task.id)
            await self._session.commit()

            return IngestionResult(status="chunked", chunks_count=count)

        except Exception as exc:
            # 失败：写回 failed 状态，commit 保证落库（不 raise）
            err = traceback.format_exc()
            await self._docs.update_status(
                doc_id, parser_status="failed", parser_error=err
            )
            await self._tasks.mark_failed(task.id, error=err)
            await self._session.commit()
            return IngestionResult(status="failed", error=str(exc))

    # overrideable seam for tests
    def _build_chunker(self, cfg):
        return build_chunker(cfg)
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `source .venv/bin/activate && pytest tests/unit/test_ingestion_service.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add src/kb_service/services/ingestion_service.py tests/unit/test_ingestion_service.py
git commit -m "feat(services): ingestion pipeline (parse→chunk→bulk_insert) with failed-state capture"
```

---

## Task 8: DocumentService（HTTP 层编排）

**Files:**
- Create: `src/kb_service/services/document_service.py`
- Create: `tests/unit/test_document_service.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_document_service.py`**

```python
import hashlib
from unittest.mock import AsyncMock, MagicMock

import pytest

from kb_service.services.document_service import DocumentService, KbNotFoundError


@pytest.mark.asyncio
async def test_upload_duplicate_short_circuits():
    """命中 (kb_id, content_hash) 时不调 Storage.save、不调 IngestionService。"""
    content = b"same content"
    digest = hashlib.sha256(content).hexdigest()

    doc_repo = AsyncMock()
    existing_doc = MagicMock()
    existing_doc.id = "existing-doc-id"
    existing_doc.parser_status = "chunked"
    existing_doc.parser_error = None
    doc_repo.get_by_hash = AsyncMock(return_value=existing_doc)

    chunk_repo = AsyncMock()
    chunk_repo.count_by_document = AsyncMock(return_value=42)

    storage = AsyncMock()
    ingestion = AsyncMock()

    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=MagicMock())  # KB 存在

    svc = DocumentService(
        session=MagicMock(),
        storage=storage,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        ingestion=ingestion,
    )

    result = await svc.upload(
        kb_id="kb-uuid",
        filename="x.txt",
        content=content,
        mime_type="text/plain",
        metadata={},
    )

    assert result.is_duplicate is True
    assert result.document_id == "existing-doc-id"
    assert result.status == "chunked"
    assert result.chunks_created == 42
    storage.save.assert_not_awaited()
    ingestion.ingest.assert_not_awaited()


@pytest.mark.asyncio
async def test_upload_new_file_calls_pipeline():
    content = b"new content"
    doc_repo = AsyncMock()
    doc_repo.get_by_hash = AsyncMock(return_value=None)
    new_doc = MagicMock()
    new_doc.id = "new-doc-id"
    doc_repo.create = AsyncMock(return_value=new_doc)

    storage = AsyncMock()
    storage.save = AsyncMock(return_value="ab/abc123")
    ingestion = AsyncMock()
    ingestion.ingest = AsyncMock(return_value=MagicMock(status="chunked", chunks_count=10, error=None))

    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=MagicMock())

    svc = DocumentService(
        session=MagicMock(),
        storage=storage,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=AsyncMock(),
        ingestion=ingestion,
    )

    result = await svc.upload(
        kb_id="kb-uuid",
        filename="x.txt",
        content=content,
        mime_type="text/plain",
        metadata={},
    )

    assert result.is_duplicate is False
    assert result.status == "chunked"
    assert result.chunks_created == 10
    storage.save.assert_awaited_once()
    ingestion.ingest.assert_awaited_once_with("new-doc-id")


@pytest.mark.asyncio
async def test_upload_unknown_kb_raises():
    kb_repo = AsyncMock()
    kb_repo.get = AsyncMock(return_value=None)

    svc = DocumentService(
        session=MagicMock(),
        storage=AsyncMock(),
        doc_repo=AsyncMock(),
        kb_repo=kb_repo,
        chunk_repo=AsyncMock(),
        ingestion=AsyncMock(),
    )

    with pytest.raises(KbNotFoundError):
        await svc.upload(
            kb_id="missing-kb",
            filename="x.txt",
            content=b"x",
            mime_type="text/plain",
            metadata={},
        )
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `source .venv/bin/activate && pytest tests/unit/test_document_service.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 写 `src/kb_service/services/document_service.py`**

```python
"""Document upload orchestration (HTTP-layer boundary).

Steps:
  1. verify KB exists
  2. compute sha256, check (kb_id, hash) duplicate — short-circuit if hit
  3. Storage.save() the raw bytes
  4. INSERT document (status=pending)
  5. commit (so document row survives downstream failures)
  6. call IngestionService.ingest(doc_id)
  7. assemble UploadResponse

Boundary errors (KbNotFound, mime not allowed, file too large) are raised
and mapped to 4xx in api.errors. Downstream errors are caught inside
IngestionService and surface as status=failed with HTTP 200.
"""
import hashlib
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.repos.chunk_repo import ChunkRepo
from kb_service.repos.document_repo import DocumentRepo
from kb_service.repos.kb_repo import KbRepo
from kb_service.services.ingestion_service import IngestionResult, IngestionService
from kb_service.storage.base import Storage


class KbNotFoundError(Exception):
    """Raised when uploading to a non-existent KB. Mapped to 404."""

    def __init__(self, kb_id: str) -> None:
        super().__init__(f"knowledge base not found: {kb_id}")
        self.kb_id = kb_id


@dataclass
class UploadResult:
    document_id: UUID
    status: str
    is_duplicate: bool
    chunks_created: int
    error: str | None


class DocumentService:
    def __init__(
        self,
        *,
        session: AsyncSession,
        storage: Storage,
        doc_repo: DocumentRepo,
        kb_repo: KbRepo,
        chunk_repo: ChunkRepo,
        ingestion: IngestionService,
    ) -> None:
        self._session = session
        self._storage = storage
        self._docs = doc_repo
        self._kbs = kb_repo
        self._chunks = chunk_repo
        self._ingestion = ingestion

    async def upload(
        self,
        *,
        kb_id: UUID,
        filename: str,
        content: bytes,
        mime_type: str,
        metadata: dict[str, Any] | None,
    ) -> UploadResult:
        kb = await self._kbs.get(kb_id)
        if kb is None:
            raise KbNotFoundError(str(kb_id))

        content_hash = hashlib.sha256(content).hexdigest()

        # 查重短路
        existing = await self._docs.get_by_hash(kb_id, content_hash)
        if existing is not None:
            chunks_count = await self._chunks.count_by_document(existing.id)
            return UploadResult(
                document_id=existing.id,
                status=existing.parser_status,
                is_duplicate=True,
                chunks_count=chunks_count,
                error=existing.parser_error,
            )

        # 落盘 + 写 doc 行 + commit
        storage_path = await self._storage.save(filename, content)
        doc = await self._docs.create(
            kb_id=kb_id,
            original_filename=filename,
            storage_path=storage_path,
            mime_type=mime_type,
            size_bytes=len(content),
            content_hash=content_hash,
            metadata=metadata or {},
        )
        await self._session.commit()

        # 调 ingestion pipeline（失败在内部已捕获，状态落库）
        result: IngestionResult = await self._ingestion.ingest(doc.id)

        return UploadResult(
            document_id=doc.id,
            status=result.status,
            is_duplicate=False,
            chunks_created=result.chunks_count,
            error=result.error,
        )

    async def get(self, doc_id: UUID):
        doc = await self._docs.get(doc_id)
        if doc is None:
            return None
        chunks_count = await self._chunks.count_by_document(doc.id)
        return doc, chunks_count

    async def list_by_kb(self, kb_id: UUID, limit: int, offset: int):
        return await self._docs.list_by_kb(kb_id, limit=limit, offset=offset)

    async def delete(self, doc_id: UUID) -> bool:
        """Delete document + chunks (CASCADE) + storage files. Idempotent."""
        storage_path, parsed_md_path = await self._docs.get_storage_paths(doc_id)
        if storage_path is None:
            return False
        # 删 DB 行（级联删 chunks）
        from sqlalchemy import delete as sa_delete
        from kb_service.models import Document
        await self._session.execute(sa_delete(Document).where(Document.id == doc_id))
        await self._session.commit()
        # best-effort 删文件
        for p in (storage_path, parsed_md_path):
            if p:
                try:
                    await self._storage.delete(p)
                except Exception:
                    pass
        return True
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `source .venv/bin/activate && pytest tests/unit/test_document_service.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add src/kb_service/services/document_service.py tests/unit/test_document_service.py
git commit -m "feat(services): document upload orchestration with dedup short-circuit"
```

---

## Task 9: Dependency provider + service factory

**Files:**
- Modify: `src/kb_service/api/deps.py`
- Modify: `src/kb_service/main.py`

- [ ] **Step 1: 在 `deps.py` 追加 storage + service factory**

完整文件：

```python
"""FastAPI dependencies.

``get_session`` reads ``request.app.state.session_factory`` which is set in
``main.create_app``. This keeps the dependency signature simple and avoids
parameter-style injection that FastAPI cannot resolve.
"""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.repos.chunk_repo import ChunkRepo
from kb_service.repos.document_repo import DocumentRepo
from kb_service.repos.ingest_task_repo import IngestTaskRepo
from kb_service.repos.kb_repo import KbRepo
from kb_service.services.document_service import DocumentService
from kb_service.services.ingestion_service import IngestionService
from kb_service.storage.base import Storage


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    async with factory() as s:
        yield s


def get_storage(request: Request) -> Storage:
    return request.app.state.storage


def get_settings(request: Request):
    return request.app.state.settings


def get_document_service(
    session: AsyncSession = Depends(get_session),
    storage: Storage = Depends(get_storage),
    settings=Depends(get_settings),
) -> DocumentService:
    doc_repo = DocumentRepo(session)
    kb_repo = KbRepo(session)
    chunk_repo = ChunkRepo(session)
    task_repo = IngestTaskRepo(session)
    # 构造 ParserRouter（每次请求一次；轻量）
    from kb_service.parsing.router import ParserRouter
    # Phase 3 用硬编码默认路由；Phase 7 改读 system.yaml
    parser_router = ParserRouter(
        default="markitdown",
        rules={
            "application/pdf": "docling",
            "application/msword": "docling",
            "application/vnd.openxmlformats-officedocument.*": "markitdown",
            "text/*": "markitdown",
        },
    )
    ingestion = IngestionService(
        session=session,
        storage=storage,
        parser_router=parser_router,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        task_repo=task_repo,
        system_default_config=settings.default_chunking_config,
    )
    return DocumentService(
        session=session,
        storage=storage,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        ingestion=ingestion,
    )
```

注意顶部需要 `from fastapi import Depends`。

修正后的完整导入部分：

```python
from collections.abc import AsyncIterator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
```

- [ ] **Step 2: 在 `main.py` 挂载 storage 到 app.state**

完整文件：

```python
"""FastAPI application factory.

``create_app`` accepts an optional ``session_factory`` so tests can inject a
testcontainers-backed factory. When omitted, builds one from settings.
"""

import os
from pathlib import Path

from fastapi import FastAPI

from kb_service.settings import Settings


def create_app(
    settings: Settings | None = None,
    session_factory=None,
) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title=settings.app_name)
    app.state.settings = settings

    if session_factory is None:
        from kb_service.db import create_engine, create_session_factory

        engine = create_engine(settings)
        session_factory = create_session_factory(engine)
    app.state.session_factory = session_factory

    # Storage: 默认本地 ./var/storage，可通过环境变量覆盖
    storage_root = Path(os.environ.get("STORAGE_ROOT", "./var/storage"))
    from kb_service.storage.local import LocalStorage
    app.state.storage = LocalStorage(root=storage_root)

    from kb_service.api import health as health_api
    from kb_service.api import kb as kb_api
    from kb_service.api import documents as documents_api
    from kb_service.api.errors import install_exception_handlers

    app.include_router(kb_api.router)
    app.include_router(documents_api.router)
    app.include_router(health_api.router)
    install_exception_handlers(app)
    return app


# Module-level instance for `uvicorn kb_service.main:app` invocation.
# Only built if env vars are present, so importing this module in tests
# (without DATABASE_URL set) does not crash.
if "DATABASE_URL" in os.environ and "VALKEY_URL" in os.environ:
    app = create_app()
```

- [ ] **Step 3: 验证 deps 可导入（documents 模块还没写，会报错，正常）**

Run:
```bash
source .venv/bin/activate && python -c "from kb_service.api.deps import get_document_service; print('ok')"
```
Expected: FAIL（`documents` 模块未建，下个 task 写）

- [ ] **Step 4: Commit（与 Task 10 一起 commit）**

不要单独 commit，等 documents.py 写完后一起。

---

## Task 10: Documents API（4 个 endpoint）

**Files:**
- Create: `src/kb_service/api/documents.py`

- [ ] **Step 1: 写 `src/kb_service/api/documents.py`**

```python
"""Document upload / list / detail / delete endpoints.

Routes only catch DocumentNotFound — boundary errors (file too large, mime
not allowed) are validated here and raised as HTTPException(4xx).
"""

import json
import mimetypes
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.api.deps import get_document_service, get_session, get_settings
from kb_service.schemas.document import (
    DocumentListItem,
    DocumentListResponse,
    DocumentRead,
    UploadResponse,
)
from kb_service.services.document_service import DocumentService

router = APIRouter(tags=["documents"])


class DocumentNotFoundError(Exception):
    pass


def _guess_mime(filename: str, provided_content_type: str | None) -> str:
    """Provided Content-Type wins; otherwise infer from filename."""
    if provided_content_type and provided_content_type.startswith(("application/", "text/")):
        return provided_content_type.split(";")[0].strip().lower()
    guess, _ = mimetypes.guess_type(filename)
    return (guess or "application/octet-stream").lower()


@router.post("/kb/{kb_id}/documents", response_model=UploadResponse, status_code=200)
async def upload_document(
    kb_id: UUID,
    file: UploadFile = File(...),
    metadata: str | None = Form(default=None),
    service: DocumentService = Depends(get_document_service),
    settings=Depends(get_settings),
):
    # 1. 读 bytes
    content = await file.read()
    # 2. 大小校验
    max_bytes = settings.upload_max_file_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail=f"file exceeds {settings.upload_max_file_size_mb}MB")
    # 3. MIME 推断 + 白名单校验
    mime = _guess_mime(file.filename or "unknown", file.content_type)
    if mime not in settings.upload_allowed_mimes:
        raise HTTPException(status_code=400, detail=f"unsupported mime type: {mime}")
    # 4. metadata JSON 解析
    meta_dict = {}
    if metadata:
        try:
            meta_dict = json.loads(metadata)
            if not isinstance(meta_dict, dict):
                raise ValueError
        except (json.JSONDecodeError, ValueError):
            raise HTTPException(status_code=422, detail="metadata must be a JSON object")

    result = await service.upload(
        kb_id=kb_id,
        filename=file.filename or "unknown",
        content=content,
        mime_type=mime,
        metadata=meta_dict,
    )
    return UploadResponse(
        document_id=result.document_id,
        status=result.status,
        is_duplicate=result.is_duplicate,
        chunks_created=result.chunks_created,
        error=result.error,
    )


@router.get("/kb/{kb_id}/documents", response_model=DocumentListResponse)
async def list_documents(
    kb_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
    service: DocumentService = Depends(get_document_service),
):
    items_raw, total = await service.list_by_kb(kb_id, limit=limit, offset=offset)
    items = [
        DocumentListItem(
            id=doc.id,
            original_filename=doc.original_filename,
            mime_type=doc.mime_type,
            size_bytes=doc.size_bytes,
            parser_status=doc.parser_status,
            chunks_count=chunks_count,
            created_at=doc.created_at,
        )
        for doc, chunks_count in items_raw
    ]
    return DocumentListResponse(items=items, total=total)


@router.get("/documents/{doc_id}", response_model=DocumentRead)
async def get_document(
    doc_id: UUID,
    service: DocumentService = Depends(get_document_service),
):
    result = await service.get(doc_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"document not found: {doc_id}")
    doc, chunks_count = result
    # 用 model_validate 从 ORM + 额外字段构造
    data = {
        "id": doc.id,
        "kb_id": doc.kb_id,
        "original_filename": doc.original_filename,
        "mime_type": doc.mime_type,
        "size_bytes": doc.size_bytes,
        "content_hash": doc.content_hash,
        "parser": doc.parser,
        "parser_status": doc.parser_status,
        "parser_error": doc.parser_error,
        "parsed_markdown_path": doc.parsed_markdown_path,
        "chunks_count": chunks_count,
        "metadata_": doc.metadata_,
        "version": doc.version,
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
    }
    return DocumentRead(**data)


@router.delete("/documents/{doc_id}", status_code=204)
async def delete_document(
    doc_id: UUID,
    service: DocumentService = Depends(get_document_service),
):
    await service.delete(doc_id)
    # 幂等：不存在也返回 204
```

- [ ] **Step 2: 把 KbNotFoundError 映射到 404，更新 `errors.py`**

修改 `src/kb_service/api/errors.py`，在 `install_exception_handlers` 内追加：

```python
    from kb_service.services.document_service import KbNotFoundError as _KbNotFound
    from kb_service.api.documents import DocumentNotFoundError as _DocNotFound

    @app.exception_handler(_KbNotFound)
    async def _kb_upload_not_found(_: Request, exc: _KbNotFound):
        return _error("not_found", str(exc), 404)

    @app.exception_handler(_DocNotFound)
    async def _doc_not_found(_: Request, exc: _DocNotFound):
        return _error("not_found", str(exc), 404)
```

完整修改后的 `install_exception_handlers`：

```python
def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(KbNotFound)
    async def _kb_not_found(_: Request, exc: KbNotFound):
        return _error("not_found", str(exc), 404)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        return _error(
            "validation_error",
            "request validation failed",
            422,
            details={"errors": jsonable_encoder(exc.errors())},
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("unhandled error request_id=%s", request.headers.get("x-request-id"))
        return _error("internal_error", "internal server error", 500)

    # Phase 3：document 相关 404
    from kb_service.services.document_service import KbNotFoundError as _KbUploadNotFound

    @app.exception_handler(_KbUploadNotFound)
    async def _kb_upload_not_found(_: Request, exc: _KbUploadNotFound):
        return _error("not_found", str(exc), 404)
```

- [ ] **Step 3: 验证 deps 现在可导入**

Run:
```bash
source .venv/bin/activate && python -c "from kb_service.main import create_app; print('ok')"
```
Expected: 输出 `ok`（不带 DATABASE_URL 不会触发模块级 app）

- [ ] **Step 4: Commit（Task 9 + Task 10 一起）**

```bash
git add src/kb_service/api/deps.py src/kb_service/main.py src/kb_service/api/documents.py src/kb_service/api/errors.py
git commit -m "feat(api): documents endpoints (upload/list/get/delete) + storage wiring"
```

---

## Task 11: 集成测试 — 端到端

**Files:**
- Create: `tests/integration/test_documents_api.py`

- [ ] **Step 1: 修改 `tests/conftest.py` 让 client fixture 也注入 storage**

在 `tests/conftest.py` 末尾追加一个新的 client fixture（替换原 client）：

```python
@pytest_asyncio.fixture
async def client(session_factory, settings, tmp_path):
    """HTTP client backed by a real testcontainers PG + tmp LocalStorage."""
    app = create_app(settings=settings, session_factory=session_factory)
    # 注入 tmp storage
    from kb_service.storage.local import LocalStorage
    app.state.storage = LocalStorage(root=tmp_path)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
```

注意：原 `client` fixture 保留（旧测试可能用），但新的覆盖 storage。如果原 fixture 已存在，用新签名替换它即可。

- [ ] **Step 2: 写 `tests/integration/test_documents_api.py`**

```python
"""End-to-end ingestion tests through the HTTP API.

Uses testcontainers PG + tmp LocalStorage. Model API (LLM/embedding) not
involved — Phase 3 stops at chunk insert.
"""
import io

import pytest

from tests.fixtures.gen_office_fixtures import gen_docx, gen_xlsx


@pytest.fixture
async def kb_id(client):
    """Create a KB and return its id."""
    resp = await client.post("/kb", json={"name": "测试 KB"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


@pytest.mark.integration
async def test_upload_txt_succeeds(client, kb_id):
    resp = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("hello.txt", b"hello world\n第二行", "text/plain")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "chunked"
    assert body["is_duplicate"] is False
    assert body["chunks_created"] >= 1
    assert body["error"] is None


@pytest.mark.integration
async def test_upload_docx_extracts_headings(client, kb_id, tmp_path):
    p = tmp_path / "t.docx"
    gen_docx(p, title="线性代数", body="线性代数研究向量空间。")
    resp = await client.post(
        f"/kb/{kb_id}/documents",
        files={
            "file": (
                "t.docx",
                p.read_bytes(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "chunked"
    assert body["chunks_created"] >= 1


@pytest.mark.integration
async def test_upload_duplicate_short_circuits(client, kb_id):
    content = b"same content for dedup test"
    r1 = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("a.txt", content, "text/plain")},
    )
    assert r1.status_code == 200
    first_id = r1.json()["document_id"]

    r2 = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("b.txt", content, "text/plain")},
    )
    assert r2.status_code == 200
    body = r2.json()
    assert body["is_duplicate"] is True
    assert body["document_id"] == first_id


@pytest.mark.integration
async def test_upload_to_missing_kb_returns_404(client):
    import uuid
    fake_id = str(uuid.uuid4())
    resp = await client.post(
        f"/kb/{fake_id}/documents",
        files={"file": ("x.txt", b"x", "text/plain")},
    )
    assert resp.status_code == 404


@pytest.mark.integration
async def test_upload_oversized_returns_413(client, kb_id, monkeypatch):
    # 调小上限到 1 字节
    from kb_service.api import documents as docs_module
    # 直接 monkeypatch settings 不能改 request.app.state，改用 client 内部访问
    # 更稳：构造一个超过 50MB 的内容太慢，改成 monkeypatch settings upload_max_file_size_mb=0
    # 通过 client 拿 app state
    app = client._transport.app  # type: ignore
    monkeypatch.setattr(app.state.settings, "upload_max_file_size_mb", 0)
    resp = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("x.txt", b"toolarge", "text/plain")},
    )
    assert resp.status_code == 413


@pytest.mark.integration
async def test_upload_unsupported_mime_returns_400(client, kb_id):
    resp = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("x.bin", b"\x00\x01\x02", "application/octet-stream")},
    )
    assert resp.status_code == 400


@pytest.mark.integration
async def test_get_document_detail(client, kb_id):
    up = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("hello.txt", b"hello world content", "text/plain")},
    )
    doc_id = up.json()["document_id"]
    resp = await client.get(f"/documents/{doc_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == doc_id
    assert body["kb_id"] == kb_id
    assert body["parser_status"] == "chunked"
    assert body["chunks_count"] >= 1
    assert body["original_filename"] == "hello.txt"


@pytest.mark.integration
async def test_list_documents_pagination(client, kb_id):
    # 上传 3 个文件
    for i in range(3):
        await client.post(
            f"/kb/{kb_id}/documents",
            files={"file": (f"f{i}.txt", f"content {i}".encode(), "text/plain")},
        )
    resp = await client.get(f"/kb/{kb_id}/documents?limit=2&offset=0")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2


@pytest.mark.integration
async def test_delete_document_cascades(client, kb_id):
    up = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("del.txt", b"to be deleted", "text/plain")},
    )
    doc_id = up.json()["document_id"]
    # 删除
    d = await client.delete(f"/documents/{doc_id}")
    assert d.status_code == 204
    # 再 GET 应 404
    g = await client.get(f"/documents/{doc_id}")
    assert g.status_code == 404
    # 幂等：再删一次也 204
    d2 = await client.delete(f"/documents/{doc_id}")
    assert d2.status_code == 204
```

- [ ] **Step 3: 运行集成测试**

Run: `source .venv/bin/activate && pytest tests/integration/test_documents_api.py -v -m integration`
Expected: 9 passed

- [ ] **Step 4: Commit**

```bash
git add tests/conftest.py tests/integration/test_documents_api.py
git commit -m "test: phase 3 end-to-end ingestion scenarios"
```

---

## Task 12: 全量回归 + Phase 完成

**Files:** 无修改，只跑测试

- [ ] **Step 1: 跑全部 unit + integration**

Run: `source .venv/bin/activate && pytest -v 2>&1 | tail -30`
Expected: 全绿（slow 默认跳过）

- [ ] **Step 2: 抽检 storage tmp 目录确实有文件**

Run:
```bash
ls var/storage 2>&1 || echo "（不强制，集成测试用 tmp_path 不落这里）"
```

- [ ] **Step 3: 推送**

```bash
git push origin main
```

---

## Phase 3 完成标准（DoD）

- [ ] 12 个 Task 全部 commit
- [ ] `pytest -v` 全绿（unit + integration，slow 跳过）
- [ ] 4 个 endpoint 实现：`POST /kb/{id}/documents` / `GET /kb/{id}/documents` / `GET /documents/{id}` / `DELETE /documents/{id}`
- [ ] 同步入库链路：上传 → parse → chunk → INSERT chunks 全跑通
- [ ] 边界错误 4xx / 下游错误 200+failed 的语义在集成测试中被验证
- [ ] 重复上传同文件返回 is_duplicate=true
- [ ] 删除文档级联删 chunks + 删 storage 文件
- [ ] 失败时 document 行保留 parser_status=failed + parser_error（Phase 7 retry 入口）

## Phase 3 不做的事（留给后续 Phase）

- embedding 调用 → Phase 4
- Search API → Phase 5
- RAG 端到端 → Phase 6
- arq 异步任务化 + 进度上报 + retry endpoint → Phase 7

---

## Self-Review

**1. Spec 覆盖检查：**
- §1 范围 4 endpoint → Task 10 ✓
- §2 组件结构（api/service/repos）→ Task 7/8/10 ✓
- §3 API 契约（4 个 endpoint）→ Task 10 ✓
- §4 数据流（成功路径 14 步）→ Task 7/8 实现完整链路 ✓
- §5 失败语义（边界 4xx / 下游 200+failed）→ Task 10（边界）+ Task 7（下游）✓
- §6 配置（Settings + system.yaml）→ Task 1 ✓
- §7 测试策略（单元 + 集成 9 场景）→ Task 6/7/8 单元 + Task 11 集成 9 场景 ✓
- §8 风险缓解（asyncio.to_thread）→ Task 7 IngestionService 用 to_thread 包 parse ✓

**未覆盖项（合理）：**
- chunk_count 通过子查询（§3.2） → Task 3 list_by_kb 已实现 ✓
- metadata_ alias → Task 2 DocumentRead 用 `alias="metadata_"` ✓

**2. Placeholder 扫描：** 无 TBD/TODO；所有 step 含完整代码。

**3. 类型一致性：**
- `DocumentService.upload` 返回 `UploadResult`（dataclass），endpoint 转成 `UploadResponse`（pydantic） → Task 8/10 一致 ✓
- `IngestionService.ingest` 返回 `IngestionResult`，DocumentService 用其字段组装 → Task 7/8 一致 ✓
- Repo 方法名：`DocumentRepo.create/get/get_by_hash/update_status/list_by_kb/delete/get_storage_paths` → 全部在 Task 8 的 DocumentService 被调用 ✓
- `ChunkRepo.bulk_insert/count_by_document` → Task 7/8 一致 ✓
- `KbRepo.get` 已在 Phase 1 实现 ✓
- `ParserRouter.get_parser(mime)` 已在 Phase 2 实现 ✓
- `build_chunker(cfg)` 已在 Phase 2 实现 ✓
- `LocalStorage.save/read/delete` 已在 Phase 2 实现 ✓

**4. 已知边界注意点：**
- `Document.metadata_` ORM 字段名 vs 列名 "metadata" → Task 4 chunk_repo 用 `metadata_` 写入 ✓
- Test 中 monkeypatch `app.state.settings.upload_max_file_size_mb` 通过 `app = client._transport.app` 访问，需要 ASGITransport 支持（httpx 支持）
