# Phase 3: 同步入库链路 — 设计文档

| 项 | 值 |
|---|---|
| 项目 | 沈阳城市建设学院 AI 基座 — 知识检索与向量服务（Phase 3） |
| 版本 | v1.0 |
| 日期 | 2026-06-26 |
| 状态 | 待用户审阅 |
| 关联文档 | `docs/superpowers/specs/2026-06-25-knowledge-base-design.md`（主 spec，§3.1 入库流程、§4 配置、§5 错误处理）、`docs/superpowers/plans/2026-06-25-phase1-foundation.md`、`docs/superpowers/plans/2026-06-26-phase2-parsing-chunking.md` |

---

## 0. 背景与定位

Phase 1 落地了 DB / ORM / KB CRUD / 配置 schema / 部署骨架；Phase 2 落地了独立可测的 `storage/` + `parsing/` + `chunking/` 三个纯 Python 子包。

**Phase 3 串联两端**：交付一个端到端的同步入库链路 —— 客户端上传文件 → 同步执行 parse → chunk → INSERT chunks 到 chunk 表（`embedding` 字段留 NULL）。完成后可以 `GET /documents/{id}` 看到文档状态与 chunks 数量。

**Phase 3 不做：**
- embedding 调用（Phase 4）
- Search API（Phase 5）
- RAG 端到端（Phase 6）
- arq 异步任务化（Phase 7）

成功路径下，文档上传响应即可拿到 doc_id 与 status=`chunked`；chunk 已写入 chunk 表。

---

## 1. 范围与边界

**新增端点：**
- `POST /kb/{kb_id}/documents` — 上传单文件，同步走完整入库链路
- `GET /kb/{kb_id}/documents?limit=20&offset=0` — 文档列表（带分页）
- `GET /documents/{doc_id}` — 文档详情
- `DELETE /documents/{doc_id}` — 删除文档（级联删 chunks + 删 storage 文件）

**复用已有：**
- ORM：`KnowledgeBase` / `Document` / `Chunk` / `IngestTask`（Phase 1 已建，**无需 migration 变更**）
- `kb_service.storage.local.LocalStorage`（Phase 2 已建）
- `kb_service.parsing.router.ParserRouter` + `kb_service.parsing.markitdown_parser.MarkItDownParser`（Phase 2 已建）
- `kb_service.chunking.factory.build_chunker`（Phase 2 已建）
- `kb_service.schemas.config.ChunkingConfig`（Phase 1 已建）

**不在 Phase 3 范围：**
- 文档元数据 schema 强制校验（KB 的 `metadata_schema` 字段 Phase 3 不启用）
- docling slow 测试的真实模型加载
- 入库的异步任务化 / 进度上报 / 重试 endpoint
- embedding、Search、RAG

---

## 2. 组件结构

```
src/kb_service/
├── api/
│   └── documents.py          # 新增：上传/列表/详情/删除 endpoint
├── services/
│   ├── document_service.py   # 新增：HTTP 层编排（接收→hash→查重→save→INSERT doc→调 IngestionService）
│   └── ingestion_service.py  # 新增：parse→chunk→INSERT chunks（被 endpoint 和未来 arq worker 共用）
├── repos/
│   ├── document_repo.py      # 新增：Document CRUD
│   ├── chunk_repo.py         # 新增：批量 INSERT chunks + count + delete by doc_id
│   └── ingest_task_repo.py   # 新增：任务状态记录
└── storage/                  # 已有（Phase 2）

tests/
├── unit/
│   ├── test_ingestion_service.py   # mock parser/chunker，验证状态机/失败语义
│   └── test_document_service.py    # 查重/落盘行为
└── integration/
    └── test_documents_api.py       # 真实 testcontainers PG，多格式端到端
```

### 2.1 职责边界

- **`documents.py` (API)**：HTTP 层。multipart 解析、文件大小校验、KB 存在性校验、调用 `document_service`。不含业务逻辑。
- **`document_service.py`**：算 sha256 → 查 `(kb_id, content_hash)` 是否已存在（重复 → 直接返回现有 doc_id + status）→ `Storage.save()` 落原始文件 → INSERT document（status=pending）→ 调 `IngestionService.ingest(doc_id)` → 组装响应返回。
- **`ingestion_service.py`**：核心 pipeline。`ParserRouter.get_parser(mime).parse()` → md 存档到 storage → `build_chunker(config).chunk()` → 批量 `chunk_repo.bulk_insert()`。每一步更新 ingest_task stage。失败时把 document.parser_status=failed + parser_error 写回，**不抛**（同步调用方靠查 status 判断）。

### 2.2 关键设计点

- **`IngestionService` 接受 doc_id（不接 bytes）**：自己从 storage 读、从 DB 读 mime/config —— 这样 Phase 7 arq worker 直接传 doc_id 即可复用，无重构成本。
- **ChunkingConfig 解析顺序**（spec §4.1）：`document.chunking_config_override` → `kb.default_chunking_config` → 系统默认（来自 `config/system.yaml` 的 `default_chunking_config`）。IngestionService 内一个 `_resolve_chunking_config(doc, kb)` 私有方法集中处理。
- **CPU 密集用 `asyncio.to_thread`**：docling 解析是 CPU/IO 混合，MarkItDown 较快；为不阻塞 event loop，`parse()` 调用统一用 `asyncio.to_thread(parser.parse, ...)` 包裹。chunking 通常 < 100ms 可直接调用。

---

## 3. API 契约

### 3.1 `POST /kb/{kb_id}/documents` — 上传单文件

```
Content-Type: multipart/form-data
Body:
  file:        <binary>                    # 必传
  metadata:    {"学院": "数学教研室", ...}  # 可选 JSON string，默认 {}
```

**Response 200**（成功或重复）：
```json
{
  "document_id": "uuid",
  "status": "chunked" | "failed",
  "is_duplicate": true | false,
  "chunks_created": 42,
  "error": "..." | null
}
```

**Response 400**：KB 不存在 / 文件超 50MB / MIME 不在 `allowed_mimes` 白名单
**Response 422**：multipart 格式错误
**Response 500**：内部异常

### 3.2 `GET /kb/{kb_id}/documents?limit=20&offset=0` — 列表

```json
{
  "items": [
    {
      "id": "uuid",
      "original_filename": "x.pdf",
      "mime_type": "application/pdf",
      "size_bytes": 12345,
      "parser_status": "chunked",
      "chunks_count": 42,
      "created_at": "2026-06-26T10:00:00Z"
    }
  ],
  "total": 100
}
```

- `limit` 默认 20，上限 100；`offset` 默认 0
- 按 `created_at DESC` 排序
- `chunks_count` 通过 `LEFT JOIN chunk` + `GROUP BY` 或子查询算出

### 3.3 `GET /documents/{doc_id}` — 详情

```json
{
  "id": "uuid",
  "kb_id": "uuid",
  "original_filename": "x.pdf",
  "mime_type": "application/pdf",
  "size_bytes": 12345,
  "content_hash": "sha256...",
  "parser": "markitdown",
  "parser_status": "chunked",
  "parser_error": null,
  "parsed_markdown_path": "ab/abc123...",
  "chunks_count": 42,
  "metadata": {},
  "version": 1,
  "created_at": "2026-06-26T10:00:00Z",
  "updated_at": "2026-06-26T10:00:05Z"
}
```

### 3.4 `DELETE /documents/{doc_id}` — 删除

- 级联删 chunks（DB FK `ON DELETE CASCADE` 已在 Phase 1 migration 中）
- 调 `Storage.delete()` 删原始文件和 parsed md（best-effort，文件丢失不报错）
- 返回 `204 No Content`
- 幂等：不存在也返回 204

### 3.5 MIME 推断

- 客户端传的 multipart `Content-Type` 头优先
- 否则用 filename 后缀 + `mimetypes.guess_type` 兜底
- 最终 MIME 必须落在 `Settings.allowed_mimes` 白名单内，否则 400

---

## 4. 数据流

### 4.1 成功路径

```
[Client POST /documents]
        │
        ▼
[documents.py]
  multipart 解析 + 文件大小校验 (≤50MB) + KB 存在性校验 + MIME 白名单校验
        │
        ▼
[document_service.upload()]
   1. 计算 content_hash = sha256(file_bytes)
   2. 查 document WHERE kb_id=? AND content_hash=?
      ├─ 已存在 → 直接查现有 doc 最新状态返回（is_duplicate=true）✦短路✦
      │         响应字段：status=现有 doc 的 parser_status，
      │         chunks_count=现有 chunk 数（SELECT count(*) WHERE document_id=...），
      │         error=现有 parser_error 或 null；不重新解析、不重写 chunks
      └─ 不存在 → 继续
   3. Storage.save(filename, bytes) → storage_path
   4. INSERT document (parser_status=pending, version=1)
   5. INSERT ingest_task (stage=parsing, started_at=now, progress=0)
   6. 调 IngestionService.ingest(doc_id)
        │
        ▼
[ingestion_service.ingest(doc_id)]
   7. 读 document + kb；解析 ChunkingConfig (doc.override → kb.default → yaml 默认)
   8. ParserRouter.get_parser(mime).parse(bytes, ...)
      → ParseResult(markdown, parser_name, metadata)
      (用 asyncio.to_thread 包裹，避免阻塞 event loop)
   9. Storage.save(parsed.md) → parsed_markdown_path
  10. build_chunker(config).chunk(markdown, source_mime=mime) → list[Chunk]
  11. chunk_repo.bulk_insert(doc_id, kb_id, chunks)  # 单事务
  12. UPDATE document SET parser_status=chunked, parser=?, parsed_markdown_path=?
  13. UPDATE ingest_task SET stage=done, progress=100, finished_at=now
  14. 返回 IngestionResult(status=chunked, chunks_count=N)
        │
        ▼
[document_service] 组装 UploadResponse 返回 200
```

### 4.2 关键点

- **步骤 2 查重短路**：节省下游开销 + 实现"重复上传即查即得"
- **步骤 11 批量 INSERT**：用 SQLAlchemy `insert(Chunk).values([...]).returning(Chunk.id)` 一次性写 N 行；典型 1MB 文档约 200-500 chunks，单事务毫秒级
- **步骤 12/13 与 11 同一 session**：失败则一起回滚到步骤 4 的 pending 状态（见 §5）
- **parsed_md 存档**：满足澄清问题 B（"换切分策略重切不重跑解析"），开销极小

---

## 5. 失败语义（边界错误 vs 下游错误）

### 5.1 边界错误（document_service 阶段，HTTP 4xx 直接拒，不留 document 行）

| 触发 | HTTP | 行为 |
|---|---|---|
| KB 不存在 | 404 | 拒收 |
| 文件大小 > 50MB | 413 | 拒收 |
| MIME 不在白名单 | 400 | 拒收 |
| multipart 解析失败 | 422 | 拒收 |

边界错误下：**不写 document 行，不调 Storage.save**（save 在查重之后）。

> 注：`sha256` 命中已存在 **不是错误**，短路返回 200 + `is_duplicate=true`。

### 5.2 下游错误（ingestion_service 阶段，持久化 failed 状态）

document 行已经写入（status=pending）、原始文件已落盘，此时解析/切分失败：

1. 捕获异常 → 记 `parser_error = traceback.format_exc()`
2. `UPDATE document SET parser_status=failed, parser_error=?`
3. `UPDATE ingest_task SET stage=failed, error=?, finished_at=now`
4. **session.commit()**（确保失败状态落库，不回滚）
5. 同步返回 `UploadResponse(status=failed, error=..., chunks_created=0)`
6. **HTTP 仍是 200**（边界才 4xx）

### 5.3 关键点

- 边界错误 → 4xx，不持久化
- 下游错误 → 200 + status=failed，document 行保留（Phase 7 retry 接口能复活）
- 解析出的 parsed_md 如果 chunk 阶段失败，仍然保留 `parsed_markdown_path`（下次 retry 跳过解析）
- chunk 阶段失败时，已 bulk_insert 的部分会被同一事务回滚（不留半截 chunks）

---

## 6. 配置与依赖变更

### 6.1 依赖

- `python-multipart`（Phase 1 已装）✓
- `mimetypes`（标准库）✓
- 复用 Phase 2 的 `markitdown` / `tiktoken` extras（集成测试需要）✓
- **无新增依赖**

### 6.2 `config/system.yaml` 新增

```yaml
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

### 6.3 `Settings`（pydantic-settings）

新增字段：
- `upload_max_file_size_mb: int = 50`
- `upload_allowed_mimes: list[str] = [...]`（默认值与 yaml 一致）

`Settings` 在 `documents.py` 通过 `request.app.state.settings` 暴露给边界校验。

### 6.4 ORM

**Phase 3 不改 ORM、不加 migration。** 复用 Phase 1 已建的 `Document` / `Chunk` / `IngestTask` / `KnowledgeBase` 表结构。

---

## 7. 测试策略

### 7.1 单元测试（不依赖 DB / 文件系统）

**`tests/unit/test_ingestion_service.py`** — mock `ParserRouter`、`build_chunker`、`chunk_repo`、`Storage`：

- 成功路径 → 验证调用顺序、document/ingest_task 状态更新、parsed_md 存档
- parser 抛异常 → 验证 status=failed + parser_error 非空 + 不抛
- chunker 抛异常 → 同上
- ChunkingConfig 解析优先级：doc.override > kb.default > 系统默认
- chunk 阶段失败 → parsed_markdown_path 仍写入、bulk_insert 回滚（通过 mock 验证未 commit）

**`tests/unit/test_document_service.py`** — mock `document_repo`、`Storage`、`IngestionService`：

- 命中 content_hash → 短路返回、不调 Storage.save、不调 IngestionService
- 新文件 → 调 Storage.save、INSERT document、调 IngestionService

### 7.2 集成测试（testcontainers 真 PG + LocalStorage tmp_path）

**`tests/integration/test_documents_api.py`**：

| 场景 | 验证 |
|---|---|
| 上传 txt | 200 status=chunked，chunks_count > 0；chunks 表可 SELECT |
| 上传 docx（用 Phase 2 的 `gen_docx`） | 200 status=chunked，markdown 中的标题落到 chunk.section_path |
| 重复上传同文件 | 第二次 is_duplicate=true、document_id 不变、chunks 未重复写入 |
| 上传到不存在的 KB | 404，未写 document 行 |
| 上传超大文件（临时调 max 到 1KB） | 413 |
| 上传不支持 MIME | 400 |
| 模拟解析失败（损坏 MIME 走 docling 路径，docling 未装 → RouterConfigError） | 200 status=failed，document 行存在、parser_error 含 traceback |
| DELETE 文档 | chunks 级联删、文件从 storage 删、再 GET 返回 404 |
| GET 列表分页 | limit/offset 正确、total 字段正确 |

复用 Phase 1 的 `tests/conftest.py`（async session + testcontainers postgres fixture）。

### 7.3 不测

- docling 真实解析（Phase 2 的 slow 测试已隔离）
- embedding（Phase 4）
- arq 异步（Phase 7）

---

## 8. 风险与开放问题

| 风险 | 缓解 |
|---|---|
| 50MB 文件同步跑 docling 可能 30s+，HTTP 客户端超时 | 教学场景平均 1MB（< 3s）；超大 PDF 同步响应慢由 Phase 7 arq 异步化根治。Phase 3 在 `Settings` 暴露 `max_file_size_mb` 让运维可调小 |
| 同步处理阻塞 event loop | `IngestionService` 内的 CPU 密集（docling 解析）用 `asyncio.to_thread` 包一层；MarkItDown / chunking 本身够快可不用 |
| MarkItDown 解析某些 docx 行为不一致（标签丢失等） | Phase 3 接受现状，记录到 `parser_error`；Phase 7 重试时可切 docling |
| 集成测试用 docling 太慢 | 集成测试只用 txt/docx/xlsx（MarkItDown 路径），不跑 PDF；docling slow 测试 Phase 2 已隔离 |
| chunk 表已存在但 embedding=NULL，Phase 5 检索如何处理 | Phase 4 embedding provider 会批量 backfill；Phase 3 不暴露检索 API，无影响 |
| parsed_md 占用 storage 双倍空间 | md 文本压缩比高，1MB 源文档 → 几十 KB md，开销可忽略；未来可加 LRU 清理（YAGNI 现在不做） |

**开放问题：** 无重大悬而未决项。Phase 3 完成后即可演示"上传文档 → chunks 入库"的完整链路。

---

## 9. 完成标准（DoD）

- 4 个 endpoint 全部实现并通过集成测试
- 单元测试覆盖：状态机、失败语义、查重短路、ChunkingConfig 优先级
- `pytest` 全绿（unit + integration，slow 仍默认跳过）
- 边界错误 4xx、下游错误 200+failed 的语义在集成测试中被验证
- 上传 txt/docx/xlsx 三种格式端到端跑通，chunks 入库可查
- 重复上传同文件返回 is_duplicate=true
- 删除文档级联删 chunks + 删 storage 文件
