# 知识检索与向量服务 — 设计文档

| 项 | 值 |
|---|---|
| 项目 | 沈阳城市建设学院 AI 基座 — AI 技术中台「知识检索与向量服务」子模块 |
| 版本 | v1.0 |
| 日期 | 2026-06-25 |
| 状态 | 待用户审阅 |
| 关联文档 | 上层目录 `【沈阳城市建设学院】AI基座建设方案-260518 终版.docx` |

---

## 0. 背景与定位

本模块是 AI 技术中台的「知识检索与向量服务」子模块（建设方案三(二)）。负责文档入库、切分、向量化、混合检索、端到端 RAG 全流程。**模块边界**：端到端负责 doc→md 解析 + 切分 + 向量化 + 检索 + 生成（覆盖了 AI 资源中台"非结构化数据智能解析"职责的教学场景部分）。

**硬约束：**

1. **私有化部署**：目标硬件为 ARM 架构（鲲鹏 920 + 昇腾 910 NPU），非 x86/CUDA。所有依赖必须确认 ARM64 镜像可用。
2. **源码交付 + 商用权**：所有依赖的开源协议必须允许商用与闭源衍生。**禁用 AGPL 类强传染协议**。
3. **多模型可配置**：LLM 与 Embedding 走外部 token 网关（DeepSeek/豆包/KIMI/智谱等 100+），按量计费。
4. **走中台网关**：鉴权、配额、限流、计费由 AI 技术中台「统一接入与服务网关」负责，本模块不做用户鉴权。
5. **教学场景**：文档为常见办公格式（PDF/Word/Excel/PPT/TXT/MD），平均约 1MB，公式/表格/图表无需特别处理。

---

## 1. 整体架构

### 1.1 组件图

```
┌─────────────────────────────────────────────────────────────────┐
│                  AI 技术中台 · 统一接入与服务网关                       │
│         (鉴权 / 配额 / 限流 / 计费 / 审计 — 非本模块，上游提供)              │
└─────────────────────────────────────────────────────────────────┘
                              ▲
                              │ HTTP/gRPC
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                  知识检索与向量服务 (本模块)                            │
│                                                                  │
│  ┌─────────────┐   ┌─────────────┐   ┌─────────────────────┐  │
│  │  Ingest API │   │ Search API  │   │  RAG API (端到端)    │  │
│  │ 上传/列表/删除│   │ 混合检索 TopK│   │  问题→检索→生成     │  │
│  └──────┬──────┘   └──────┬──────┘   └──────────┬──────────┘  │
│         │                 │                     │              │
│         ▼                 ▼                     │              │
│  ┌──────────────────────────────────────────────┐              │
│  │      Orchestration Core (薄轮子,自研)         │◄─────────────┤
│  │  · 切分器 (A 固定 / B 结构 / D 按类型)        │              │
│  │  · 检索融合 (vector + BM25 + filter, RRF)    │              │
│  │  · Rerank 流水线                             │              │
│  │  · Prompt 模板 + Citation 校验               │              │
│  │  · 拒答规则引擎                              │              │
│  └────┬───────────────┬────────────┬────────────┘              │
│       │               │            │                            │
│       ▼               ▼            ▼                            │
│  ┌─────────┐    ┌──────────┐  ┌──────────────┐                 │
│  │ 解析器   │    │ 向量/全文 │  │ 模型 Provider │                 │
│  │ 路由层   │    │ 存储层    │  │ (LLM/Emb/    │                 │
│  │         │    │          │  │  Rerank 工厂) │                 │
│  └────┬────┘    └────┬─────┘  └──────┬───────┘                 │
│       │              │               │                          │
└───────┼──────────────┼───────────────┼──────────────────────────┘
        │              │               │
        ▼              ▼               ▼
   ┌─────────┐   ┌──────────┐    ┌──────────────┐
   │ docling │   │PostgreSQL│    │外部 Token 网关│
   │MarkItDown│  │+pgvector │    │(DeepSeek/豆包 │
   │(MIT)    │   │+zhparser │    │/KIMI/bge API)│
   └─────────┘   └──────────┘    └──────────────┘

   异步任务:      arq + Valkey (大文件解析/批量向量化)
   原始文件存储:   本地 FS + Storage 接口抽象 (未来可切 MinIO/S3)
```

### 1.2 三个对外 API

- **Ingest API**：文档上传、列表、删除、重试、状态查询
- **Search API**：混合检索，返回 Top-K chunks + citation（不含 LLM 生成）
- **RAG API**：端到端，问题 → 检索 → LLM 流式生成答案 + citation

所有 API 通过中台网关访问，本模块不做用户鉴权（透传 `actor` 字段供审计）。

### 1.3 关键设计决策

| 决策 | 选择 | 理由 |
|---|---|---|
| 框架 | FastAPI (MIT) | Python 主流，性能好，OpenAPI 自动生成 |
| 向量库 | pgvector on PostgreSQL | 单库搞定向量+全文+元数据+配置；信创首选；ARM 镜像成熟 |
| BM25 实现 | PG 原生 tsvector + ts_rank_cd | 避免 paradedb AGPL 风险 |
| 中文分词 | zhparser 或 pg_jieba | BSD/MIT 类协议，PG 全文检索兼容 |
| 文档解析 | docling (PDF) + MarkItDown (Office) | 均 MIT 协议；docling 替代 AGPL 的 MinerU |
| 检索框架 | 自研薄轮子 | 完全可控、源码干净、学校易维护；不引入 LangChain/LlamaIndex |
| 重排 | bge-reranker | MIT 协议 |
| 异步任务 | arq + Valkey | 轻量；进程重启可恢复；缓存本就要装 |
| 文件存储 | 本地 FS + Storage 抽象接口 | 简单；保留未来切 MinIO 的能力 |
| LLM/Embedding | 外部 Token 网关，Provider 工厂 | 可配置，符合建设方案备注 |

### 1.4 协议清单（License Appendix，交付物一部分）

| 组件 | 协议 | 商用 |
|---|---|---|
| FastAPI | MIT | ✅ |
| PostgreSQL | PostgreSQL License (BSD-like) | ✅ |
| pgvector | PostgreSQL License | ✅ |
| zhparser | BSD | ✅ |
| pg_jieba | MIT | ✅ |
| docling | MIT | ✅ |
| MarkItDown | MIT | ✅ |
| bge-m3 / bge-reranker | MIT | ✅ |
| arq | MIT | ✅ |
| Redis | RSAL/SSPL（用 Valkey 替代 → BSD-3） | ⚠️ 用 Valkey |
| MinIO (备用) | AGPL ❌ → 暂不引入 | — |
| MinerU | AGPL ❌ → 不用 | — |
| paradedb pg_search | AGPL ❌ → 不用 | — |

> **Redis 风险点**：Redis 自 7.4 起转 RSALv2/SSPL，非 OSI 认可的开源协议。**用 Valkey（Linux 基金会托管，BSD-3）替代 Redis**，API 兼容，私有化部署合规。spec 中的"Redis"语义上都指向 Valkey。

---

## 2. 数据模型

PostgreSQL 单库存储所有结构化数据，共 7 张表（6 业务表 + 1 模板表）。

### 2.1 `knowledge_base` — 知识库

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | uuid PK | |
| `name` | text | "数学教研室"、"教务处政策" |
| `description` | text | |
| `default_chunking_config` | jsonb | KB 级默认切分配置 |
| `default_search_config` | jsonb | KB 级默认检索配置 |
| `default_rag_config` | jsonb | KB 级默认 RAG 配置 |
| `metadata_schema` | jsonb | 允许的元数据字段定义（学院/学科/课程枚举约束） |
| `created_at` / `updated_at` | timestamptz | |

### 2.2 `document` — 文档

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | uuid PK | |
| `kb_id` | uuid FK → kb | |
| `original_filename` | text | |
| `storage_path` | text | 抽象路径，`Storage` 接口解析 |
| `mime_type` | text | 解析路由依据 |
| `size_bytes` | bigint | |
| `content_hash` | text sha256 | 去重依据 |
| `parser` | text enum | `docling`/`markitdown` |
| `parser_status` | text enum | `pending`/`parsing`/`chunked`/`failed` |
| `parser_error` | text | 失败原因 |
| `parsed_markdown_path` | text | 解析后 md 存档（重切复用） |
| `chunking_config_override` | jsonb | 文档级覆盖（NULL = 用 KB 默认） |
| `metadata` | jsonb | 文档元数据 |
| `version` | int | 重传自增 |
| `created_at` / `updated_at` | | |

**唯一约束**：`(kb_id, content_hash)` 防重复上传。

### 2.3 `chunk` — 切分片段

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | uuid PK | |
| `document_id` | uuid FK → document | |
| `kb_id` | uuid FK → kb | 冗余加速过滤 |
| `ordinal` | int | 文档内序号 |
| `content` | text | chunk 文本 |
| `token_count` | int | |
| `section_path` | text | 结构切分时记录："1.2.3 函数极限" |
| `metadata` | jsonb | 继承自文档 + chunk 级补充（页码、表格序号） |
| `tsv` | tsvector | 触发器自动维护（中文分词 zhparser/pg_jieba） |
| `embedding` | vector(1024) | pgvector，bge-m3 = 1024 维 |
| `created_at` | | |

**索引：**
- `CREATE INDEX USING hnsw ON chunk (embedding vector_cosine_ops)`
- `CREATE INDEX ON chunk USING gin (tsv)`
- `CREATE INDEX ON chunk (kb_id)`
- `CREATE INDEX ON chunk (document_id)`
- `CREATE INDEX ON chunk USING gin (metadata jsonb_path_ops)`

### 2.4 `ingest_task` — 入库异步任务

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | uuid PK | |
| `document_id` | uuid FK | |
| `stage` | enum | `parsing`/`chunking`/`embedding`/`indexing`/`done`/`failed` |
| `progress` | int 0-100 | |
| `error` | text | |
| `started_at` / `finished_at` | | |

### 2.5 `model_provider` — 模型配置

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | uuid PK | |
| `name` | text | "DeepSeek-V3"、"bge-m3-emb" |
| `kind` | enum | `llm`/`embedding`/`rerank` |
| `provider` | text | `deepseek`/`doubao`/`kimi`/`zhipu`/`bge_api`/`bge_local` |
| `endpoint` | text | API base URL |
| `api_key_ref` | text | 密钥引用名（实际密钥在 env/vault） |
| `model_name` | text | API 调用 model 参数 |
| `dimension` | int | 仅 embedding 用 |
| `config` | jsonb | temperature/max_tokens 等 |
| `is_active` | bool | |
| `created_at` | | |

### 2.6 `prompt_template` — Prompt 模板

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | uuid PK | |
| `name` | text | "default_academic"、"policy_analysis" |
| `kind` | enum | `rag_system`/`rag_user`/`query_rewrite` |
| `template` | text | Jinja2 模板，变量 `{{query}}`/`{{contexts}}` |
| `description` | text | |

通过管理 API 热更新，无需重启。

### 2.7 `audit_log` — 审计

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | bigint PK | |
| `actor` | text | 中台透传的用户 ID |
| `action` | text | `ingest`/`search`/`rag`/`config_change` |
| `target` | text | 资源标识 |
| `request_meta` | jsonb | |
| `tokens_used` | int | LLM token 用量（计费依据） |
| `latency_ms` | int | |
| `created_at` | | |

---

## 3. 数据流

### 3.1 Ingestion 流程

```
[Client] ─POST /kb/{id}/documents─► [Ingest API]
                                       │
                              ┌────────┴─────────┐
                              │ 1. metadata 校验  │
                              │    (符合 KB schema)│
                              │ 2. sha256 计算    │
                              │ 3. 查重           │
                              └────────┬─────────┘
                                       ▼
                              Storage.save() 抽象
                              INSERT document (pending)
                              INSERT ingest_task
                              arq.enqueue(parse_task)
                                       │
                              ┌────────┴─────────────────────┐
                              │ (异步 worker)                │
                              │                              │
                              │ STAGE 1: 解析                │
                              │   mime 路由 → docling / MM   │
                              │   保存 md → parsed_md_path   │
                              │                              │
                              │ STAGE 2: 切分                │
                              │   doc.chunking_config_override│
                              │     fallback kb.default      │
                              │   策略 A/B/D                │
                              │                              │
                              │ STAGE 3: 向量化              │
                              │   批量 embedding API         │
                              │   失败重试 3 次              │
                              │                              │
                              │ STAGE 4: 入库                │
                              │   INSERT chunks (事务)       │
                              │   触发器算 tsv               │
                              │   HNSW 索引更新              │
                              └──────────────────────────────┘
```

**关键约束：**
- 解析失败不阻塞其他文档；`parser_status=failed` 可手动重试
- 失败从失败 stage 继续（不必从头解析），用 `idempotency_key=doc_id+stage`
- 批量 embedding 一次 API 调用所有 chunk（bge-m3 支持 batch）

### 3.2 Search 流程（混合检索）

```
POST /kb/{id}/search
  body: { query, channels?, filters?, top_k, rerank? }

       ┌──────────────────────┐
       │ Orchestration.retrieve│
       └──────────┬───────────┘
                  │
       ┌──────────┼──────────────────────┐
       ▼          ▼                      ▼
   Vector 召回   BM25 召回          元数据过滤
   (并行)        (并行)              (SQL WHERE
   embed(query)  ts_rank_cd(         metadata @> filter)
   ORDER BY <=>  tsv, q)
   LIMIT 5*k     LIMIT 5*k
       │          │                      │
       └────┬─────┘                      │
            ▼                            │
       RRF 融合 ◄─────────────────────────┘
       去重 by chunk_id
            │
            ▼
       Top 3*k 候选
            │
            ▼
       Rerank (可选)
       bge-reranker cross-encoder
            │
            ▼
       返回 top_k chunks
       每条含: chunk_id, content, score,
              source: {document_id, filename,
                       section_path, page, metadata}
```

**关键参数：**
- 过度召回：每通道 5×top_k，融合后 3×top_k，rerank 后 top_k
- 融合算法：RRF，`score = Σ 1/(60 + rank_i)`
- 过滤下推到 SQL，不在应用层过滤

### 3.3 RAG 流程（端到端 + 拒答）

```
POST /kb/{id}/rag
  body: { query, filters?, rag_config? }

   ① (可选) Query 改写
      LLM 把口语 query → 多个规范 query
      (默认关闭，配置开启)

   ② 多路检索
      每个改写 query 跑 Search 流程
      合并去重

   ③ 拒答判定
      if vector_top1_score < min_score_threshold → 拒答
      if (vector_top1 - vector_top_k) < min_top_k_score_gap → 拒答
      任一满足即拒答

   ④ Prompt 拼装
      System + Context[top chunks, 带 [n] 编号] + User query
      Jinja2 模板渲染

   ⑤ LLM 调用
      model_provider(kind=llm), 流式 SSE

   ⑥ 后处理
      Citation 校验: 剔除不存在的引用编号
      记 audit_log: tokens_used, latency
```

**拒答规则：** 任一条件满足即拒答（宁缺毋滥）：
- `vector_top1_score < min_score_threshold`（默认 0.55）→ 没有显著相关结果
- `vector_top1_score - vector_top_k_score < min_top_k_score_gap`（默认 0.15）→ 无显著命中

返回 `200 OK` 业务正常，body:
```json
{
  "answer": "抱歉，知识库内未找到与您问题相关的内容。",
  "refused": true,
  "reason": "low_score",
  "citations": []
}
```

---

## 4. 配置体系

### 4.1 配置层级（高优先级覆盖低）

```
请求级 (API 调用时传)
   ▲
文档级 chunking_config_override  ◄── 仅切分配置
   ▲
KB 级 default_*_config
   ▲
系统级 system_config (yaml/env)  ◄── 部署级，不可被业务覆盖
```

### 4.2 切分配置 schema

```jsonc
{
  "strategy": "structural",           // "fixed" | "structural" | "by_type"
  "fixed": {                          // strategy=fixed 时使用
    "chunk_size_tokens": 500,
    "overlap_tokens": 50,
    "split_by": "sentence"            // "char" | "sentence" | "token"
  },
  "structural": {                     // strategy=structural 时使用
    "min_heading_level": 1,
    "max_heading_level": 4,
    "max_tokens_per_chunk": 800,
    "fallback_strategy": "fixed",
    "fallback": { /* 同 fixed */ }
  },
  "by_type": {                        // strategy=by_type 时使用
    "pdf":   { "strategy": "structural", /* ... */ },
    "docx":  { "strategy": "structural", /* ... */ },
    "pptx":  { "strategy": "slide", "max_slides_per_chunk": 3 },
    "xlsx":  { "strategy": "row", "max_rows_per_chunk": 50 },
    "txt":   { "strategy": "fixed", /* ... */ }
  }
}
```

### 4.3 检索配置 schema

```jsonc
{
  "channels": {
    "vector": { "enabled": true,  "weight": 1.0 },
    "bm25":   { "enabled": true,  "weight": 1.0 },
    "filter": { "enabled": true }
  },
  "top_k": 10,
  "over_fetch_multiplier": 5,
  "rerank": {
    "enabled": true,
    "provider_id": "<model_provider.id>",
    "candidate_multiplier": 3
  },
  "fusion": {
    "algorithm": "rrf",              // "rrf" | "weighted"
    "rrf_k": 60
  }
}
```

### 4.4 RAG 配置 schema

```jsonc
{
  "query_rewrite": {
    "enabled": false,                // 默认关闭
    "num_queries": 3,
    "provider_id": "<llm_provider.id>"
  },
  "retrieval": { /* 继承 search_config，可覆盖 */ },
  "refusal": {
    "enabled": true,
    "min_score_threshold": 0.55,
    "min_top_k_score_gap": 0.15,
    "custom_message": "抱歉，知识库内未找到与您问题相关的内容。"
  },
  "generation": {
    "provider_id": "<llm_provider.id>",
    "temperature": 0.2,
    "max_tokens": 1024,
    "stream": true
  },
  "prompt_template_id": "default_academic",
  "citation": {
    "style": "numbered",
    "enforce_validation": true
  }
}
```

### 4.5 解析路由（系统级 yaml）

```yaml
# config/system.yaml
parser_routing:
  default: docling
  rules:
    - mime: ["application/pdf", "application/msword*"]
      parser: docling
    - mime: ["application/vnd.openxmlformats-officedocument.*"]
      parser: markitdown
    - mime: ["text/*"]
      parser: markitdown
```

### 4.6 配置校验

API 入口用 Pydantic schema 校验，不合法直接 400：

- `strategy=fixed` 但缺 `fixed` 字段 → 400
- `rerank.enabled=true` 但没指定 `provider_id` → 400
- `top_k` 不在 [1, 100] → 400
- 文档级 `chunking_config_override` 必须符合 KB 允许的策略子集

### 4.7 API Key 管理

- API Key 永不入库
- DB 只存 `api_key_ref`（如 `"DEEPSEEK_API_KEY"`）
- 实际密钥在 K8s Secret / env / vault
- 运行时热加载：服务每隔 60s 重读 env，配置变更无需重启

---

## 5. 错误处理 & 可观测性

### 5.1 错误处理分层

**L1 — HTTP 入口层**：FastAPI 全局异常处理，统一响应
```jsonc
{ "error": { "code": "string", "message": "string", "request_id": "...", "details": {} } }
```

状态码语义：

| 码 | 含义 |
|---|---|
| 400 | 配置错误 / 不支持的文件格式 |
| 401/403 | 鉴权失败（中台网关已挡） |
| 404 | KB/Document 不存在 |
| 409 | 内容 hash 重复 / 名称冲突 |
| 413 | 文件超限 |
| 422 | Pydantic 校验失败 |
| 429 | 限流 |
| 500 | 内部异常 |
| 502 | 下游模型 API 不可达 |
| 504 | 解析/LLM 超时 |

**L2 — 业务异常层**：自定义异常类
- `ConfigValidationError` (400)
- `DocumentTooLargeError` (413)
- `DuplicateDocumentError` (409)
- `ParserError` (500，记录到 `document.parser_error`)
- `EmbeddingProviderError` (502，触发重试)
- `LLMProviderError` (502，触发重试)

**L3 — 基础设施层**：tenacity 重试
- 外部 API (LLM/Embedding/Rerank)：3 次重试，指数退避 [1s, 2s, 4s]，仅对 5xx/超时
- PG 操作：死锁自动重试（SQLAlchemy 内置）
- 解析器（docling/markitdown）：不自动重试，标 failed

### 5.2 Ingestion 状态机

```
created ──► pending ──► parsing ──► chunking ──► embedding ──► indexing ──► done
                │           │           │              │              │
                │           ▼           ▼              ▼              ▼
                │         failed ◄──────┴──────────────┴──────────────┘
                │           │
                │           └──► retry ──► (重投到失败 stage)
                ▼
            rejected (hash 重复 / metadata 不符)
```

- 每个 stage 失败，`ingest_task.error` 记完整 stack trace
- 重试从失败的 stage 继续
- 解析过的 md 持久化，重试复用

### 5.3 可观测性

**结构化日志（JSON 输出到 stdout）：**
```jsonc
{
  "ts": "2026-06-25T10:23:11Z",
  "level": "info",
  "service": "kb-service",
  "request_id": "req_abc123",
  "actor": "user_zhang",
  "event": "search.completed",
  "kb_id": "...",
  "latency_ms": 187,
  "meta": { "vector_ms": 50, "bm25_ms": 35, "rerank_ms": 100 }
}
```

**Prometheus 指标：**
```
kb_ingest_total{kb_id, stage, status}
kb_ingest_duration_seconds{stage}
kb_search_total{kb_id, channels}
kb_search_latency_seconds
kb_rag_total{kb_id, refusal="yes|no"}
kb_tokens_used{provider_id, kind="input|output"}
kb_db_connections_in_use
kb_arq_queue_depth
kb_provider_errors{provider_id}
```

**OpenTelemetry：** 留埋点接口，不强制接后端（学校可能无 APM）。Span 结构：
- 入口 Span（HTTP）
- 子 Span：parse / chunk / embed / retrieve / rerank / llm

### 5.4 健康检查

```
GET /healthz  # liveness，进程活着 → 200
GET /readyz   # readiness，PG/Valkey 通 → 200（不 ping 模型 provider，防雪崩）
```

---

## 6. 测试策略

### 6.1 测试金字塔

```
   E2E (HTTP)          ~5%
   集成 (testcontainers) ~25%
   单元 (pytest)        ~70%
```

### 6.2 单元测试覆盖

| 模块 | 关键测试点 |
|---|---|
| 切分器 | fixed/structural/by_type 三策略；超长节降级；中英混排；空文档 |
| 解析路由 | 按 MIME 路由；未知 MIME 抛 ConfigValidationError |
| 检索融合 | RRF 算法；多通道去重；空结果 |
| 拒答规则 | score 低于阈值拒答；top-k 差距太小拒答；正常返回 |
| Prompt 模板 | Jinja2 渲染；变量缺失报错；XSS 转义 |
| Citation 校验 | 编造引用剔除；多引用合并；编号重排 |
| 配置覆盖 | 请求级 > 文档级 > KB 级 优先级 |
| Pydantic schema | 所有配置项非法值校验 |

**目标覆盖率：核心业务逻辑 ≥ 85%。**

### 6.3 集成测试（testcontainers）

真 PG（含 pgvector + zhparser）+ 真 Valkey，不 mock 基础设施。模型 API 用 `respx` mock。

| 场景 | 验证点 |
|---|---|
| 端到端入库 | 上传 PDF → 4 stage 完成 → chunk 入库 → tsvector 触发器生效 |
| HNSW 索引 | 写入后立即可查；召回正确 |
| 全文检索 | 中文分词；BM25 排序 |
| 元数据过滤 | `metadata @>` 走 GIN（EXPLAIN 验证） |
| 失败重试 | embed API 5xx → 重试 3 次 → failed |
| 状态机幂等 | 任务崩溃 → 重启 → 不重复解析 |
| 配置热更 | prompt_template 改了不重启生效 |
| 并发检索 | 100 QPS 并发，无死锁 |

### 6.4 E2E 场景

1. 教学：建 KB → 上传多格式文档 → 等待 done → 检索"极限定义" → 返回带 citation
2. 拒答：检索 KB 中不存在的内容 → 返回 refused=true
3. 多 KB 隔离：KB1 和 KB2 间切换检索，结果不串
4. RAG 流式：SSE 收到完整答案，引用与 chunk 对应

### 6.5 测试数据与工具

- `tests/fixtures/` 真实教学文档样本（5-10 个，覆盖各格式，中英混排，含表格/标题层级）作为交付物
- `vcr.py` 录制模型 API 响应，CI 不调真 API

### 6.6 性能基准（pytest-benchmark）

每次发版对比，回退 > 20% CI 失败：
- 检索延迟 P50/P95（10 万 chunk 规模）
- 单文档入库耗时（1MB PDF）
- 100 QPS 并发吞吐

---

## 7. 部署

### 7.1 Docker Compose（开发 / 单机私有化）

服务：
- `kb-api`（FastAPI 应用）
- `kb-worker`（arq 异步任务）
- `postgres`（含 pgvector + zhparser/pg_jieba 扩展）
- `valkey`（替代 Redis）
- `prometheus`（可选）

镜像要求：**全部使用 ARM64 镜像**，匹配鲲鹏 920 + 昇腾 910 硬件。

### 7.2 K8s（生产私有化）

- Deployment: `kb-api`、`kb-worker`（HPA 自动扩缩）
- StatefulSet: `postgres`（带 PVC）、`valkey`
- ConfigMap: `system.yaml`
- Secret: API Keys（K8s Secret 加密）
- Service: ClusterIP（仅通过中台网关暴露）
- Pod 健康检查：`/healthz`（liveness）、`/readyz`（readiness）

### 7.3 数据持久化

- PostgreSQL 数据：PVC 或外接信创数据库（人大金仓 / 达梦，pgvector 兼容性需验证）
- 原始文件：本地 PVC（`LocalStorage`）或对象存储（未来 `S3Storage`）
- 配置 & 元数据：在 PG 内

---

## 8. 风险与开放问题

| 风险 | 缓解 |
|---|---|
| 信创数据库（人大金仓/达梦）是否兼容 pgvector | 部署前做兼容性测试；如不兼容，用原生 PostgreSQL ARM 镜像作为兜底 |
| 昇腾 NPU 上的本地 embedding 推理（如学校选本地化） | 默认走外部 API；如需本地化，走 CANN + MindIE |
| 大 KB（百万 chunk）下的 HNSW 内存 | HNSW 参数 m=16, ef_construction=64 起步；监控内存 |
| 多模型切换导致 embedding 维度变化 | 切换 embedding 模型强制 reembed 全部 chunks |
| 中文分词质量（zhparser 基于 scws） | 备选 pg_jieba（基于结巴分词）；做对比测试 |

---

## 附录 A：API 概览

```
POST   /kb                                    创建知识库
GET    /kb                                    列出
GET    /kb/{kb_id}                            详情
PATCH  /kb/{kb_id}                            更新（含默认配置）
DELETE /kb/{kb_id}                            删除

POST   /kb/{kb_id}/documents                  上传文档 (multipart)
GET    /kb/{kb_id}/documents                  列出
GET    /documents/{doc_id}                    详情（含 ingest_task 状态）
DELETE /documents/{doc_id}                    删除
POST   /documents/{doc_id}/retry              重试失败的入库

POST   /kb/{kb_id}/search                     混合检索
POST   /kb/{kb_id}/rag                        端到端 RAG (SSE)

GET    /admin/model-providers                 列模型
POST   /admin/model-providers                 新增
PATCH  /admin/model-providers/{id}            更新
DELETE /admin/model-providers/{id}            删除

GET    /admin/prompt-templates                列模板
POST   /admin/prompt-templates                新增
PATCH  /admin/prompt-templates/{id}           更新

GET    /healthz
GET    /readyz
GET    /metrics                               Prometheus
```
