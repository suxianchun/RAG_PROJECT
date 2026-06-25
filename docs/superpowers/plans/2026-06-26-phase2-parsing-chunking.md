# Phase 2: 解析 + 切分 — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现可独立测试的文档解析 + 切分库：Storage 抽象、MIME 路由的 docling/MarkItDown 解析、fixed/structural/by_type 三种切分策略。产出纯 Python 模块，**不触碰 DB**（Phase 3 才接入入库流水线）。

**Architecture:** 三个独立子包：`storage/`（文件抽象）、`parsing/`（doc→md）、`chunking/`（md→chunks）。三者通过清晰的数据类（`ParseResult` / `Chunk`）串联。所有切分器对**纯文本/markdown 工作**，解析器只负责把任意格式转 md。

**Tech Stack:** Python 3.13 / docling (PDF) / markitdown (Office/Txt) / tiktoken (token 计数) / pytest

**Reference Spec:** `docs/superpowers/specs/2026-06-25-knowledge-base-design.md` §1.3、§3.1、§4.2

**Phase 1 衔接：** 复用 `kb_service.schemas.config.ChunkingConfig` 作为切分器配置入口；产出 `Chunk` 数据类将在 Phase 3 直接映射到 ORM。

---

## 文件结构（Phase 2 产出）

```
src/kb_service/
├── storage/
│   ├── __init__.py
│   ├── base.py              # Storage Protocol + StorageError
│   └── local.py             # LocalStorage (本地 FS，按 hash 分桶)
├── parsing/
│   ├── __init__.py
│   ├── base.py              # Parser Protocol + ParseResult 数据类
│   ├── router.py            # route(mime) -> Parser，读 system.yaml
│   ├── markitdown_parser.py # 办公文档/文本 → md
│   └── docling_parser.py    # PDF → md（依赖较重，独立 extras）
└── chunking/
    ├── __init__.py
    ├── base.py              # Chunker Protocol + Chunk 数据类
    ├── token_counter.py     # tiktoken-based 计数
    ├── markdown_utils.py    # 标题层级解析
    ├── fixed.py             # FixedChunker
    ├── structural.py        # StructuralChunker（按 MD 标题）
    └── by_type.py           # ByTypeChunker（按 MIME 派发）

tests/
├── unit/
│   ├── test_storage.py
│   ├── test_token_counter.py
│   ├── test_markdown_utils.py
│   ├── test_fixed_chunker.py
│   ├── test_structural_chunker.py
│   ├── test_by_type_chunker.py
│   └── test_parser_router.py
├── integration/
│   ├── test_markitdown_parser.py
│   └── test_docling_parser.py   # 标记 slow，CI 默认跳过
└── fixtures/
    ├── sample.txt
    ├── sample.md
    └── gen_office_fixtures.py   # 运行时生成 docx/pptx/xlsx
```

**职责约束：**
- `storage/` 不知道 parsing/chunking 的存在
- `parsing/` 不知道 chunking 的存在；只输出 `ParseResult(markdown, parser, metadata)`
- `chunking/` 只接受 markdown 字符串与 `ChunkingConfig`，不关心来源
- 三个包都不导入 FastAPI / SQLAlchemy，可在任何上下文使用

---

## Task 1: 添加 Phase 2 依赖

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: 在 `pyproject.toml` 添加 extras**

在 `[project.optional-dependencies]` 节追加：

```toml
parsing = [
    "markitdown>=0.1.6",
    "tiktoken>=0.9",
]
docling = [
    "docling>=2.16",
]
fixtures = [
    # 仅用于生成测试 docx/pptx/xlsx
    "python-docx>=1.1",
    "python-pptx>=1.0",
    "openpyxl>=3.1",
]
```

完整 `[project.optional-dependencies]` 应该是：

```toml
[project.optional-dependencies]
dev = [
    "pytest>=8.3",
    "pytest-asyncio>=0.25",
    "httpx>=0.28",
    "testcontainers[postgres]>=4.8",
]
parsing = [
    "markitdown>=0.1.6",
    "tiktoken>=0.9",
]
docling = [
    "docling>=2.16",
]
fixtures = [
    "python-docx>=1.1",
    "python-pptx>=1.0",
    "openpyxl>=3.1",
]
```

- [ ] **Step 2: 安装新 extras（不含 docling，避免下载大模型）**

Run: `source .venv/bin/activate && uv pip install -e ".[parsing,fixtures]"`
Expected: 安装成功，markitdown / tiktoken / python-docx / python-pptx / openpyxl 可导入

- [ ] **Step 3: 验证导入**

Run:
```bash
source .venv/bin/activate && python -c "
import markitdown, tiktoken, docx, pptx, openpyxl
print('ok')
"
```
Expected: 输出 `ok`

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml
git commit -m "deps: add parsing/fixtures extras (markitdown, tiktoken, office libs)"
```

---

## Task 2: Storage 抽象 + LocalStorage

**Files:**
- Create: `src/kb_service/storage/__init__.py` (空)
- Create: `src/kb_service/storage/base.py`
- Create: `src/kb_service/storage/local.py`
- Create: `tests/unit/test_storage.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_storage.py`**

```python
import pytest

from kb_service.storage.base import StorageError
from kb_service.storage.local import LocalStorage


@pytest.mark.asyncio
async def test_local_storage_roundtrip(tmp_path):
    storage = LocalStorage(root=tmp_path)
    path = await storage.save("doc.pdf", b"hello world")
    assert await storage.read(path) == b"hello world"


@pytest.mark.asyncio
async def test_local_storage_path_uses_hash_shard(tmp_path):
    storage = LocalStorage(root=tmp_path)
    path = await storage.save("doc.pdf", b"hello world")
    # 形如 ab/abcdef123456...
    parts = path.split("/")
    assert len(parts) == 2
    assert len(parts[0]) == 2
    assert len(parts[1]) >= 32


@pytest.mark.asyncio
async def test_local_storage_save_dedup(tmp_path):
    storage = LocalStorage(root=tmp_path)
    p1 = await storage.save("a.pdf", b"same")
    p2 = await storage.save("b.pdf", b"same")
    assert p1 == p2  # 内容相同 → 路径相同


@pytest.mark.asyncio
async def test_local_storage_delete(tmp_path):
    storage = LocalStorage(root=tmp_path)
    path = await storage.save("doc.pdf", b"x")
    await storage.delete(path)
    with pytest.raises(StorageError):
        await storage.read(path)


@pytest.mark.asyncio
async def test_local_storage_read_missing_raises(tmp_path):
    storage = LocalStorage(root=tmp_path)
    with pytest.raises(StorageError):
        await storage.read("ab/missing.bin")
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_storage.py -v`
Expected: FAIL（`ModuleNotFoundError: kb_service.storage`）

- [ ] **Step 3: 写 `src/kb_service/storage/base.py`**

```python
"""Storage abstraction. LocalStorage today; S3Storage later without API change."""

from typing import Protocol


class StorageError(Exception):
    """Raised on read/delete of missing keys, permission issues, etc."""


class Storage(Protocol):
    async def save(self, key: str, data: bytes) -> str:
        """Persist bytes under a logical key; return a storage path
        (opaque to callers — pass it back to read/delete)."""
        ...

    async def read(self, storage_path: str) -> bytes:
        ...

    async def delete(self, storage_path: str) -> None:
        ...
```

- [ ] **Step 4: 写 `src/kb_service/storage/local.py`**

```python
"""LocalStorage: writes files under a root directory, sharded by content-hash
prefix to avoid single-directory bloat.
"""

import hashlib
from pathlib import Path

from kb_service.storage.base import StorageError


class LocalStorage:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, storage_path: str) -> Path:
        # storage_path 形如 "ab/abcdef..." — 防穿越
        p = (self.root / storage_path).resolve()
        if not str(p).startswith(str(self.root.resolve())):
            raise StorageError(f"path escapes storage root: {storage_path}")
        return p

    async def save(self, key: str, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        shard = digest[:2]
        filename = digest
        storage_path = f"{shard}/{filename}"
        target = self._resolve(storage_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(data)
        return storage_path

    async def read(self, storage_path: str) -> bytes:
        p = self._resolve(storage_path)
        if not p.exists():
            raise StorageError(f"not found: {storage_path}")
        return p.read_bytes()

    async def delete(self, storage_path: str) -> None:
        p = self._resolve(storage_path)
        if p.exists():
            p.unlink()
```

- [ ] **Step 5: 写空 `src/kb_service/storage/__init__.py`**

空文件。

- [ ] **Step 6: 运行测试，确认通过**

Run: `pytest tests/unit/test_storage.py -v`
Expected: 5 passed

- [ ] **Step 7: Commit**

```bash
git add src/kb_service/storage/ tests/unit/test_storage.py
git commit -m "feat(storage): local fs storage with hash-sharded paths"
```

---

## Task 3: Token 计数器

**Files:**
- Create: `src/kb_service/chunking/__init__.py` (空)
- Create: `src/kb_service/chunking/token_counter.py`
- Create: `tests/unit/test_token_counter.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_token_counter.py`**

```python
from kb_service.chunking.token_counter import TokenCounter


def test_count_english():
    tc = TokenCounter()
    n = tc.count("The quick brown fox jumps over the lazy dog.")
    assert 5 <= n <= 15


def test_count_chinese():
    tc = TokenCounter()
    # 中文每字通常 1-3 个 BPE token
    n = tc.count("函数极限的定义")
    assert 4 <= n <= 20


def test_count_empty():
    tc = TokenCounter()
    assert tc.count("") == 0


def test_count_consistent():
    tc = TokenCounter()
    assert tc.count("hello") == tc.count("hello")


def test_split_by_token_budget():
    tc = TokenCounter()
    # 50 tokens of text, split into ~20-token windows
    text = " ".join(["word"] * 100)
    pieces = tc.split_by_budget(text, budget_tokens=20, overlap_tokens=5)
    assert len(pieces) >= 3
    # 每段（除最后）应该 ≤ 20 tokens + 一些容差
    for p in pieces[:-1]:
        assert tc.count(p) <= 25
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_token_counter.py -v`
Expected: FAIL

- [ ] **Step 3: 写 `src/kb_service/chunking/token_counter.py`**

```python
"""Token counter built on tiktoken (cl100k_base BPE).

Used for chunk sizing. Not the same tokenizer as embedding models (bge-m3
has its own) but a good enough approximation — chunks sized to N tokens via
tiktoken land within ±20% of the embedding model's count.
"""

import tiktoken


class TokenCounter:
    def __init__(self, encoding: str = "cl100k_base") -> None:
        self._enc = tiktoken.get_encoding(encoding)

    def count(self, text: str) -> int:
        if not text:
            return 0
        return len(self._enc.encode(text))

    def split_by_budget(
        self,
        text: str,
        budget_tokens: int,
        overlap_tokens: int = 0,
    ) -> list[str]:
        """Split text into windows of at most ``budget_tokens`` tokens.

        Overlap is in tokens. Returns the original text as a single piece if
        it fits within budget.
        """
        if not text:
            return []
        tokens = self._enc.encode(text)
        if len(tokens) <= budget_tokens:
            return [text]

        pieces: list[str] = []
        step = max(1, budget_tokens - overlap_tokens)
        i = 0
        while i < len(tokens):
            window = tokens[i : i + budget_tokens]
            pieces.append(self._enc.decode(window))
            if i + budget_tokens >= len(tokens):
                break
            i += step
        return pieces
```

- [ ] **Step 4: 写空 `src/kb_service/chunking/__init__.py`**

空文件。

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/unit/test_token_counter.py -v`
Expected: 5 passed

- [ ] **Step 6: Commit**

```bash
git add src/kb_service/chunking/__init__.py src/kb_service/chunking/token_counter.py tests/unit/test_token_counter.py
git commit -m "feat(chunking): tiktoken-based token counter with budget splitter"
```

---

## Task 4: Markdown 标题解析工具

**Files:**
- Create: `src/kb_service/chunking/markdown_utils.py`
- Create: `tests/unit/test_markdown_utils.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_markdown_utils.py`**

```python
from kb_service.chunking.markdown_utils import Heading, parse_sections


def test_parse_sections_basic():
    md = """# 第一章

正文 A

## 1.1 节

正文 B

## 1.2 节

正文 C

# 第二章

正文 D
"""
    sections = parse_sections(md)
    assert len(sections) == 4
    assert sections[0].heading.level == 1
    assert sections[0].heading.title == "第一章"
    assert "正文 A" in sections[0].body
    assert sections[1].heading.title == "1.1 节"
    assert sections[1].heading.level == 2
    assert sections[3].heading.title == "第二章"


def test_parse_sections_no_headings():
    md = "纯文本无标题"
    sections = parse_sections(md)
    assert len(sections) == 1
    assert sections[0].heading is None
    assert sections[0].body == "纯文本无标题"


def test_parse_sections_skips_code_fence_hashes():
    md = """# 标题

```python
# 这不是标题，是注释
x = 1
```

正文"""
    sections = parse_sections(md)
    # 只有一个真正的标题
    heading_titles = [s.heading.title for s in sections if s.heading]
    assert heading_titles == ["标题"]


def test_section_path_builder():
    from kb_service.chunking.markdown_utils import build_section_path

    headings = [
        Heading(level=1, title="第一章", line=1),
        Heading(level=2, title="1.1 节", line=5),
        Heading(level=3, title="1.1.1 小节", line=10),
        Heading(level=2, title="1.2 节", line=20),
    ]
    paths = [build_section_path(headings[: i + 1]) for i in range(len(headings))]
    assert paths[0] == "第一章"
    assert paths[1] == "第一章 > 1.1 节"
    assert paths[2] == "第一章 > 1.1 节 > 1.1.1 小节"
    assert paths[3] == "第一章 > 1.2 节"
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_markdown_utils.py -v`
Expected: FAIL

- [ ] **Step 3: 写 `src/kb_service/chunking/markdown_utils.py`**

```python
"""Markdown structural helpers: heading detection and section splitting.

Code fences (```...```) are respected — hashes inside them are not headings.
"""

import re
from dataclasses import dataclass

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
CODE_FENCE_RE = re.compile(r"^(\s*)```")


@dataclass
class Heading:
    level: int
    title: str
    line: int


@dataclass
class Section:
    heading: Heading | None
    body: str
    line: int  # start line


def parse_sections(markdown: str) -> list[Section]:
    """Split markdown into sections. Each section starts at a heading and
    contains all text up to the next heading of any level.
    """
    lines = markdown.splitlines()
    in_code = False
    boundaries: list[tuple[int, Heading | None]] = []  # (line_idx, heading)
    current: Heading | None = None
    current_start = 0

    for idx, line in enumerate(lines):
        if CODE_FENCE_RE.match(line):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = HEADING_RE.match(line)
        if m:
            heading = Heading(level=len(m.group(1)), title=m.group(2).strip(), line=idx)
            boundaries.append((current_start, current))
            current = heading
            current_start = idx

    boundaries.append((current_start, current))
    # Drop the leading (0, None) placeholder if real headings exist
    if len(boundaries) > 1 and boundaries[0][1] is None and boundaries[0][0] == 0:
        # If the first section has no heading and there is content, keep it
        if not lines[: boundaries[1][0]].strip() if len(boundaries) > 1 else True:
            boundaries.pop(0)

    sections: list[Section] = []
    for i, (start, heading) in enumerate(boundaries):
        end = boundaries[i + 1][0] if i + 1 < len(boundaries) else len(lines)
        body = "\n".join(lines[start:end]).strip()
        if not body and heading is None:
            continue
        sections.append(Section(heading=heading, body=body, line=start))
    return sections


def build_section_path(prior_headings: list[Heading]) -> str:
    """Build a '... > ... > ...' path from a heading and its active ancestors.

    Walks ``prior_headings`` (in order) keeping a stack: a heading at level L
    pops all stack entries with level >= L before pushing itself.
    """
    stack: list[Heading] = []
    for h in prior_headings:
        while stack and stack[-1].level >= h.level:
            stack.pop()
        stack.append(h)
    return " > ".join(h.title for h in stack)
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `pytest tests/unit/test_markdown_utils.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add src/kb_service/chunking/markdown_utils.py tests/unit/test_markdown_utils.py
git commit -m "feat(chunking): markdown section parsing with code-fence awareness"
```

---

## Task 5: Chunk 数据类 + Chunker Protocol + FixedChunker

**Files:**
- Create: `src/kb_service/chunking/base.py`
- Create: `src/kb_service/chunking/fixed.py`
- Create: `tests/unit/test_fixed_chunker.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_fixed_chunker.py`**

```python
from kb_service.chunking.base import Chunk
from kb_service.chunking.fixed import FixedChunker
from kb_service.schemas.config import ChunkingConfig, FixedChunking


def _cfg(**kw) -> ChunkingConfig:
    base = {"chunk_size_tokens": 50, "overlap_tokens": 10, "split_by": "token"}
    base.update(kw)
    return ChunkingConfig(strategy="fixed", fixed=FixedChunking(**base))


def test_fixed_chunker_short_text_single_chunk():
    chunker = FixedChunker(_cfg())
    chunks = chunker.chunk("hello world", source_mime="text/plain")
    assert len(chunks) == 1
    assert chunks[0].ordinal == 0
    assert chunks[0].section_path is None
    assert chunks[0].token_count is not None and chunks[0].token_count > 0


def test_fixed_chunker_splits_long_text():
    chunker = FixedChunker(_cfg(chunk_size_tokens=20, overlap_tokens=5))
    text = " ".join(["word"] * 200)  # 远超 20 tokens
    chunks = chunker.chunk(text, source_mime="text/plain")
    assert len(chunks) > 5
    # 序号连续
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))


def test_fixed_chunker_empty_text_returns_empty():
    chunker = FixedChunker(_cfg())
    assert chunker.chunk("", source_mime="text/plain") == []


def test_fixed_chunker_token_count_within_budget():
    chunker = FixedChunker(_cfg(chunk_size_tokens=30, overlap_tokens=0))
    text = " ".join(["word"] * 100)
    chunks = chunker.chunk(text, source_mime="text/plain")
    # 每段（最后一段除外）≤ 30 tokens + 一点容差
    for c in chunks[:-1]:
        assert c.token_count <= 32


def test_chunk_dataclass_fields():
    c = Chunk(content="x", ordinal=0, section_path="A > B", token_count=1, metadata={"page": 1})
    assert c.content == "x"
    assert c.metadata == {"page": 1}
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_fixed_chunker.py -v`
Expected: FAIL

- [ ] **Step 3: 写 `src/kb_service/chunking/base.py`**

```python
"""Chunker Protocol + Chunk dataclass.

A Chunker takes markdown text + source MIME (for by_type strategy) and
returns a list of Chunk objects. Chunks are pure data — Phase 3 will map
them to ORM rows.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from kb_service.schemas.config import ChunkingConfig


@dataclass
class Chunk:
    content: str
    ordinal: int
    section_path: str | None = None
    token_count: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class Chunker(Protocol):
    def __init__(self, config: ChunkingConfig) -> None:
        ...

    def chunk(self, markdown: str, *, source_mime: str) -> list[Chunk]:
        ...
```

- [ ] **Step 4: 写 `src/kb_service/chunking/fixed.py`**

```python
"""FixedChunker: split text into N-token windows with optional overlap.

If ``split_by='sentence'``, splits at sentence boundaries first to avoid
cutting sentences in half, then merges sentences up to budget.
"""

import re

from kb_service.chunking.base import Chunk
from kb_service.chunking.token_counter import TokenCounter
from kb_service.schemas.config import ChunkingConfig

_SENTENCE_END = re.compile(r"(?<=[。！？!?\.])\s+")


class FixedChunker:
    def __init__(self, config: ChunkingConfig) -> None:
        assert config.strategy == "fixed" and config.fixed is not None
        self._cfg = config.fixed
        self._tc = TokenCounter()

    def chunk(self, markdown: str, *, source_mime: str) -> list[Chunk]:
        if not markdown.strip():
            return []
        units = self._split_units(markdown)
        # Pack units into windows ≤ budget
        out: list[Chunk] = []
        buf: list[str] = []
        buf_tokens = 0
        budget = self._cfg.chunk_size_tokens
        overlap = self._cfg.overlap_tokens

        for u in units:
            t = self._tc.count(u)
            if buf and buf_tokens + t > budget:
                out.append("\n".join(buf))
                # 滑窗：保留尾部 overlap tokens
                buf, buf_tokens = self._keep_tail(buf, buf_tokens, overlap)
            buf.append(u)
            buf_tokens += t
        if buf:
            out.append("\n".join(buf))

        return [
            Chunk(content=c, ordinal=i, token_count=self._tc.count(c))
            for i, c in enumerate(out)
        ]

    def _split_units(self, text: str) -> list[str]:
        if self._cfg.split_by == "sentence":
            return [s for s in _SENTENCE_END.split(text) if s.strip()]
        # char / token 退化为按字符粗切后由 packer 合并
        return [text]

    def _keep_tail(self, buf: list[str], buf_tokens: int, overlap: int) -> tuple[list[str], int]:
        if overlap <= 0 or not buf:
            return [], 0
        tail: list[str] = []
        acc = 0
        for piece in reversed(buf):
            t = self._tc.count(piece)
            if acc + t > overlap:
                break
            tail.insert(0, piece)
            acc += t
        return tail, acc
```

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/unit/test_fixed_chunker.py -v`
Expected: 5 passed

- [ ] **Step 6: Commit**

```bash
git add src/kb_service/chunking/base.py src/kb_service/chunking/fixed.py tests/unit/test_fixed_chunker.py
git commit -m "feat(chunking): fixed chunker with sentence/token split + overlap"
```

---

## Task 6: StructuralChunker

**Files:**
- Create: `src/kb_service/chunking/structural.py`
- Create: `tests/unit/test_structural_chunker.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_structural_chunker.py`**

```python
from kb_service.chunking.structural import StructuralChunker
from kb_service.schemas.config import (
    ChunkingConfig,
    FixedChunking,
    StructuralChunking,
)


def _cfg(**kw) -> ChunkingConfig:
    base = {
        "min_heading_level": 1,
        "max_heading_level": 4,
        "max_tokens_per_chunk": 800,
        "fallback_strategy": "fixed",
        "fallback": FixedChunking(chunk_size_tokens=50, overlap_tokens=10, split_by="token"),
    }
    base.update(kw)
    return ChunkingConfig(strategy="structural", structural=StructuralChunking(**base))


SAMPLE_MD = """# 第一章

第一章开头。

## 1.1 节

1.1 节正文。

## 1.2 节

1.2 节正文。

# 第二章

第二章正文。
"""


def test_structural_chunks_per_section():
    chunker = StructuralChunker(_cfg())
    chunks = chunker.chunk(SAMPLE_MD, source_mime="text/markdown")
    # 至少 4 个：第一章(含 1.1, 1.2)，或 1.1/1.2/第二章 各自一段
    assert len(chunks) >= 3
    for c in chunks:
        assert c.section_path is not None


def test_structural_section_path():
    chunker = StructuralChunker(_cfg())
    chunks = chunker.chunk(SAMPLE_MD, source_mime="text/markdown")
    paths = [c.section_path for c in chunks]
    # 至少有一个 path 包含嵌套层级
    assert any("第一章 > 1.1 节" == p or "1.1 节" in (p or "") for p in paths)


def test_structural_no_headings_falls_back_to_fixed():
    chunker = StructuralChunker(_cfg())
    # 长文本无标题 → 用 fallback fixed 切
    text = " ".join(["word"] * 200)
    chunks = chunker.chunk(text, source_mime="text/plain")
    assert len(chunks) > 1
    for c in chunks:
        assert c.section_path is None  # fallback 切出来的没有 section


def test_structural_oversized_section_uses_fallback():
    # 单个 section 内容远超 max_tokens_per_chunk → 走 fallback
    long_body = " ".join(["word"] * 500)
    md = f"# 大节\n\n{long_body}\n"
    chunker = StructuralChunker(_cfg(max_tokens_per_chunk=50))
    chunks = chunker.chunk(md, source_mime="text/markdown")
    assert len(chunks) > 1
    # 所有 chunk 都带 section_path（继承父标题）
    for c in chunks:
        assert c.section_path == "大节"


def test_structural_empty_text():
    chunker = StructuralChunker(_cfg())
    assert chunker.chunk("", source_mime="text/markdown") == []
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_structural_chunker.py -v`
Expected: FAIL

- [ ] **Step 3: 写 `src/kb_service/chunking/structural.py`**

```python
"""StructuralChunker: split markdown by heading hierarchy.

Each chunk corresponds to one section (heading + body up to next heading).
Sections exceeding ``max_tokens_per_chunk`` are further split using the
configured fallback (currently only 'fixed').
"""

from kb_service.chunking.base import Chunk
from kb_service.chunking.fixed import FixedChunker
from kb_service.chunking.markdown_utils import Heading, build_section_path, parse_sections
from kb_service.chunking.token_counter import TokenCounter
from kb_service.schemas.config import ChunkingConfig, FixedChunking, StructuralChunking


class StructuralChunker:
    def __init__(self, config: ChunkingConfig) -> None:
        assert config.strategy == "structural" and config.structural is not None
        self._cfg: StructuralChunking = config.structural
        self._tc = TokenCounter()
        # 复用 FixedChunker 处理超大 section 的二次切
        fb = self._cfg.fallback
        fallback_cfg = ChunkingConfig(strategy="fixed", fixed=fb)
        self._fallback = FixedChunker(fallback_cfg)

    def chunk(self, markdown: str, *, source_mime: str) -> list[Chunk]:
        if not markdown.strip():
            return []
        sections = parse_sections(markdown)
        if not sections:
            return []

        # 收集所有 heading 用于 build_section_path
        all_headings = [s.heading for s in sections if s.heading]

        out: list[Chunk] = []
        active_stack: list[Heading] = []
        path_idx = -1

        for sec in sections:
            if sec.heading:
                # 维护 active 栈
                while active_stack and active_stack[-1].level >= sec.heading.level:
                    active_stack.pop()
                active_stack.append(sec.heading)
                path_idx += 1
                # 计算当前 section path
                section_path = build_section_path(active_stack)
            else:
                # 无标题 section（首个文档无标题块）
                section_path = None

            body = sec.body
            if not body:
                continue

            if self._tc.count(body) <= self._cfg.max_tokens_per_chunk:
                out.append(
                    Chunk(
                        content=body,
                        ordinal=0,  # 后面统一重排
                        section_path=section_path,
                        token_count=self._tc.count(body),
                    )
                )
            else:
                # section 过大 → fallback 切
                sub = self._fallback.chunk(body, source_mime=source_mime)
                for s in sub:
                    s.section_path = section_path
                    out.append(s)

        # 重排 ordinal
        for i, c in enumerate(out):
            c.ordinal = i
        return out
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `pytest tests/unit/test_structural_chunker.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add src/kb_service/chunking/structural.py tests/unit/test_structural_chunker.py
git commit -m "feat(chunking): structural chunker by markdown headings with fallback"
```

---

## Task 7: ByTypeChunker（按 MIME 派发）

**Files:**
- Create: `src/kb_service/chunking/by_type.py`
- Create: `tests/unit/test_by_type_chunker.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_by_type_chunker.py`**

```python
from kb_service.chunking.by_type import ByTypeChunker
from kb_service.schemas.config import (
    ChunkingConfig,
    FixedChunking,
    StructuralChunking,
)


def _by_type_cfg() -> ChunkingConfig:
    structural_cfg = ChunkingConfig(
        strategy="structural",
        structural=StructuralChunking(
            min_heading_level=1,
            max_heading_level=4,
            max_tokens_per_chunk=800,
            fallback_strategy="fixed",
            fallback=FixedChunking(chunk_size_tokens=50, overlap_tokens=10, split_by="token"),
        ),
    )
    fixed_cfg = ChunkingConfig(
        strategy="fixed",
        fixed=FixedChunking(chunk_size_tokens=50, overlap_tokens=10, split_by="token"),
    )
    return ChunkingConfig(
        strategy="by_type",
        by_type={
            "pdf": structural_cfg,
            "docx": structural_cfg,
            "pptx": structural_cfg,
            "xlsx": structural_cfg,
            "txt": fixed_cfg,
        },
    )


def test_by_type_routes_pdf_to_structural():
    chunker = ByTypeChunker(_by_type_cfg())
    md = "# 标题\n\n正文内容\n"
    chunks = chunker.chunk(md, source_mime="application/pdf")
    # structural 会保留 section_path
    assert any(c.section_path == "标题" for c in chunks)


def test_by_type_routes_txt_to_fixed():
    chunker = ByTypeChunker(_by_type_cfg())
    text = " ".join(["word"] * 200)
    chunks = chunker.chunk(text, source_mime="text/plain")
    assert len(chunks) > 1
    for c in chunks:
        assert c.section_path is None  # fixed 不带 section


def test_by_type_unknown_mime_falls_back_to_structural():
    chunker = ByTypeChunker(_by_type_cfg())
    md = "# 标题\n\n正文\n"
    # image/png 不在 by_type map 里，默认按 structural（更通用）
    chunks = chunker.chunk(md, source_mime="image/png")
    assert len(chunks) >= 1


def test_by_type_normalizes_mime():
    # application/vnd.openxmlformats-officedocument.wordprocessingml.document → docx
    chunker = ByTypeChunker(_by_type_cfg())
    md = "# 标题\n\n正文\n"
    chunks = chunker.chunk(md, source_mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert any(c.section_path == "标题" for c in chunks)
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_by_type_chunker.py -v`
Expected: FAIL

- [ ] **Step 3: 写 `src/kb_service/chunking/by_type.py`**

```python
"""ByTypeChunker: dispatch to a per-MIME chunker based on config.by_type.

Unknown MIME types default to a structural chunker built from the first
structural config found in by_type, or a sensible default if none.
"""

from kb_service.chunking.base import Chunk, Chunker
from kb_service.chunking.fixed import FixedChunker
from kb_service.chunking.structural import StructuralChunker
from kb_service.schemas.config import (
    ChunkingConfig,
    FixedChunking,
    StructuralChunking,
)

# 常见 Office MIME → 简短类型键
_MIME_ALIASES = {
    "application/pdf": "pdf",
    "application/msword": "docx",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "text/plain": "txt",
    "text/markdown": "md",
    "text/html": "html",
}


def _normalize_mime(mime: str) -> str:
    return _MIME_ALIASES.get(mime.lower().strip(), "pdf")  # 未知 → pdf 默认


class ByTypeChunker:
    def __init__(self, config: ChunkingConfig) -> None:
        assert config.strategy == "by_type" and config.by_type is not None
        self._by_type = config.by_type
        self._cache: dict[str, Chunker] = {}

    def _get_chunker(self, type_key: str) -> Chunker:
        if type_key in self._cache:
            return self._cache[type_key]
        cfg = self._by_type.get(type_key)
        if cfg is None:
            # 找不到时回退：用 by_type 中第一个 structural；都没有就造一个默认
            for c in self._by_type.values():
                if c.strategy == "structural":
                    cfg = c
                    break
            if cfg is None:
                cfg = ChunkingConfig(
                    strategy="structural",
                    structural=StructuralChunking(
                        min_heading_level=1,
                        max_heading_level=4,
                        max_tokens_per_chunk=800,
                        fallback_strategy="fixed",
                        fallback=FixedChunking(chunk_size_tokens=500, overlap_tokens=50),
                    ),
                )
        chunker: Chunker
        if cfg.strategy == "fixed":
            chunker = FixedChunker(cfg)
        elif cfg.strategy == "structural":
            chunker = StructuralChunker(cfg)
        else:
            # 嵌套 by_type 不支持，退化为 structural
            chunker = StructuralChunker(
                ChunkingConfig(
                    strategy="structural",
                    structural=StructuralChunking(
                        min_heading_level=1,
                        max_heading_level=4,
                        max_tokens_per_chunk=800,
                        fallback_strategy="fixed",
                        fallback=FixedChunking(chunk_size_tokens=500, overlap_tokens=50),
                    ),
                )
            )
        self._cache[type_key] = chunker
        return chunker

    def chunk(self, markdown: str, *, source_mime: str) -> list[Chunk]:
        if not markdown.strip():
            return []
        type_key = _normalize_mime(source_mime)
        return self._get_chunker(type_key).chunk(markdown, source_mime=source_mime)
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `pytest tests/unit/test_by_type_chunker.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add src/kb_service/chunking/by_type.py tests/unit/test_by_type_chunker.py
git commit -m "feat(chunking): by-type dispatcher routing mime to per-type chunker"
```

---

## Task 8: Chunker 工厂入口

**Files:**
- Create: `src/kb_service/chunking/factory.py`
- Create: `tests/unit/test_chunker_factory.py`

- [ ] **Step 1: 写失败测试 `tests/unit/test_chunker_factory.py`**

```python
import pytest

from kb_service.chunking.base import Chunker
from kb_service.chunking.factory import build_chunker
from kb_service.schemas.config import (
    ChunkingConfig,
    FixedChunking,
    StructuralChunking,
)


def test_factory_builds_fixed():
    cfg = ChunkingConfig(strategy="fixed", fixed=FixedChunking(chunk_size_tokens=100, overlap_tokens=10))
    c = build_chunker(cfg)
    assert isinstance(c, Chunker.__class__) or hasattr(c, "chunk")


def test_factory_builds_structural():
    cfg = ChunkingConfig(
        strategy="structural",
        structural=StructuralChunking(
            min_heading_level=1, max_heading_level=4, max_tokens_per_chunk=800,
            fallback_strategy="fixed",
            fallback=FixedChunking(chunk_size_tokens=500, overlap_tokens=50),
        ),
    )
    c = build_chunker(cfg)
    assert hasattr(c, "chunk")


def test_factory_builds_by_type():
    cfg = ChunkingConfig(
        strategy="by_type",
        by_type={
            "pdf": ChunkingConfig(
                strategy="fixed", fixed=FixedChunking(chunk_size_tokens=100, overlap_tokens=10)
            )
        },
    )
    c = build_chunker(cfg)
    assert hasattr(c, "chunk")
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_chunker_factory.py -v`
Expected: FAIL

- [ ] **Step 3: 写 `src/kb_service/chunking/factory.py`**

```python
"""Top-level chunker factory: pick the right Chunker from ChunkingConfig.strategy."""

from kb_service.chunking.base import Chunker
from kb_service.chunking.by_type import ByTypeChunker
from kb_service.chunking.fixed import FixedChunker
from kb_service.chunking.structural import StructuralChunker
from kb_service.schemas.config import ChunkingConfig


def build_chunker(config: ChunkingConfig) -> Chunker:
    if config.strategy == "fixed":
        return FixedChunker(config)
    if config.strategy == "structural":
        return StructuralChunker(config)
    if config.strategy == "by_type":
        return ByTypeChunker(config)
    raise ValueError(f"unknown chunking strategy: {config.strategy}")
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `pytest tests/unit/test_chunker_factory.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add src/kb_service/chunking/factory.py tests/unit/test_chunker_factory.py
git commit -m "feat(chunking): top-level factory from ChunkingConfig"
```

---

## Task 9: Parser 接口 + ParseResult

**Files:**
- Create: `src/kb_service/parsing/__init__.py` (空)
- Create: `src/kb_service/parsing/base.py`

- [ ] **Step 1: 写 `src/kb_service/parsing/base.py`**

```python
"""Parser interface + ParseResult.

A Parser takes raw bytes (+ optional source metadata) and returns markdown
plus optional parser-specific metadata (page count, OCR flags, etc.).
"""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ParseResult:
    markdown: str
    parser: str  # "docling" | "markitdown" | ...
    metadata: dict[str, Any] = field(default_factory=dict)


class Parser(Protocol):
    name: str

    def supported_mimes(self) -> set[str]:
        ...

    def parse(self, data: bytes, *, filename: str, mime_type: str) -> ParseResult:
        ...
```

- [ ] **Step 2: 写空 `src/kb_service/parsing/__init__.py`**

空文件。

- [ ] **Step 3: 验证可导入**

Run: `python -c "from kb_service.parsing.base import Parser, ParseResult; print('ok')"`
Expected: 输出 `ok`

- [ ] **Step 4: Commit**

```bash
git add src/kb_service/parsing/__init__.py src/kb_service/parsing/base.py
git commit -m "feat(parsing): parser protocol + parse result dataclass"
```

---

## Task 10: MarkItDownParser 实现

**Files:**
- Create: `src/kb_service/parsing/markitdown_parser.py`
- Create: `tests/integration/test_markitdown_parser.py`
- Create: `tests/fixtures/gen_office_fixtures.py`

- [ ] **Step 1: 写 `tests/fixtures/gen_office_fixtures.py`（运行时生成 Office 测试样本）**

```python
"""Generate small Office fixtures on demand for parser tests.

Avoids committing binary blobs to git. Run from tests; outputs go to tmp_path.
"""

from pathlib import Path


def gen_docx(path: Path, title: str = "测试文档", body: str = "这是测试正文。") -> Path:
    from docx import Document
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(body)
    doc.save(path)
    return path


def gen_pptx(path: Path) -> Path:
    from pptx import Presentation
    prs = Presentation()
    for i, (title, body) in enumerate([("第一页", "第一页内容"), ("第二页", "第二页内容")]):
        slide = prs.slides.add_slide(prs.slide_layouts[0])
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
    prs.save(path)
    return path


def gen_xlsx(path: Path) -> Path:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(["姓名", "学号", "成绩"])
    ws.append(["张三", "001", 95])
    ws.append(["李四", "002", 88])
    wb.save(path)
    return path
```

- [ ] **Step 2: 写失败测试 `tests/integration/test_markitdown_parser.py`**

```python
import pytest

from kb_service.parsing.markitdown_parser import MarkItDownParser
from tests.fixtures.gen_office_fixtures import gen_docx, gen_pptx, gen_xlsx


@pytest.fixture
def parser():
    return MarkItDownParser()


def test_supports_office_mimes(parser):
    mimes = parser.supported_mimes()
    assert "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in mimes
    assert "text/plain" in mimes


def test_parse_txt(parser):
    result = parser.parse(b"hello world", filename="x.txt", mime_type="text/plain")
    assert "hello world" in result.markdown
    assert result.parser == "markitdown"


def test_parse_docx(parser, tmp_path):
    p = gen_docx(tmp_path / "t.docx", title="标题", body="正文段落")
    result = parser.parse(p.read_bytes(), filename="t.docx",
                          mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert "标题" in result.markdown
    assert "正文段落" in result.markdown
    assert result.parser == "markitdown"


def test_parse_pptx(parser, tmp_path):
    p = gen_pptx(tmp_path / "t.pptx")
    result = parser.parse(p.read_bytes(), filename="t.pptx",
                          mime_type="application/vnd.openxmlformats-officedocument.presentationml.presentation")
    assert "第一页" in result.markdown
    assert "第二页" in result.markdown


def test_parse_xlsx(parser, tmp_path):
    p = gen_xlsx(tmp_path / "t.xlsx")
    result = parser.parse(p.read_bytes(), filename="t.xlsx",
                          mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert "张三" in result.markdown
    assert "学号" in result.markdown
```

- [ ] **Step 3: 运行测试，确认失败**

Run: `pytest tests/integration/test_markitdown_parser.py -v`
Expected: FAIL（ImportError）

- [ ] **Step 4: 写 `src/kb_service/parsing/markitdown_parser.py`**

```python
"""MarkItDown-backed parser for Office docs and plain text.

MarkItDown converts docx/pptx/xlsx/html/txt to markdown using pure-python
libraries — no model downloads, no GPU. The right default for everything
except PDF (which needs docling for layout-aware parsing).
"""

import io

from markitdown import MarkItDown

from kb_service.parsing.base import ParseResult

_SUPPORTED = {
    "text/plain",
    "text/markdown",
    "text/html",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


class MarkItDownParser:
    name = "markitdown"

    def __init__(self) -> None:
        self._md = MarkItDown()

    def supported_mimes(self) -> set[str]:
        return set(_SUPPORTED)

    def parse(self, data: bytes, *, filename: str, mime_type: str) -> ParseResult:
        # MarkItDown 接受文件流；用 BytesIO 包装
        stream = io.BytesIO(data)
        result = self._md.convert_stream(stream)
        return ParseResult(
            markdown=result.text_content,
            parser=self.name,
            metadata={"source_filename": filename, "source_mime": mime_type},
        )
```

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/integration/test_markitdown_parser.py -v`
Expected: 5 passed

- [ ] **Step 6: Commit**

```bash
git add src/kb_service/parsing/markitdown_parser.py tests/integration/test_markitdown_parser.py tests/fixtures/gen_office_fixtures.py
git commit -m "feat(parsing): markitdown parser for office docs and text"
```

---

## Task 11: Parser Router

**Files:**
- Create: `src/kb_service/parsing/router.py`
- Create: `tests/unit/test_parser_router.py`
- Modify: `config/system.yaml`

- [ ] **Step 1: 写失败测试 `tests/unit/test_parser_router.py`**

```python
import pytest

from kb_service.parsing.router import ParserRouter, RouterConfigError
from kb_service.parsing.markitdown_parser import MarkItDownParser


def test_router_routes_pdf_to_docling():
    # docling 未安装时 router 应该延迟报错或返回 markitdown fallback
    router = ParserRouter(default="markitdown", rules={
        "application/pdf": "docling",
        "application/vnd.openxmlformats-officedocument.*": "markitdown",
    })
    # 查到 docling
    name = router.pick("application/pdf")
    assert name == "docling"


def test_router_routes_docx_to_markitdown():
    router = ParserRouter(default="markitdown", rules={
        "application/pdf": "docling",
        "application/vnd.openxmlformats-officedocument.*": "markitdown",
    })
    assert router.pick("application/vnd.openxmlformats-officedocument.wordprocessingml.document") == "markitdown"


def test_router_unknown_mime_uses_default():
    router = ParserRouter(default="markitdown", rules={
        "application/pdf": "docling",
    })
    assert router.pick("image/png") == "markitdown"


def test_router_glob_pattern_matches():
    router = ParserRouter(default="markitdown", rules={
        "text/*": "markitdown",
    })
    assert router.pick("text/html") == "markitdown"
    assert router.pick("text/csv") == "markitdown"


def test_router_get_parser_returns_instance():
    from kb_service.parsing.base import Parser
    router = ParserRouter(default="markitdown", rules={})
    p = router.get_parser("text/plain")
    assert hasattr(p, "parse")
    assert p.name == "markitdown"


def test_router_get_unavailable_parser_raises():
    router = ParserRouter(default="markitdown", rules={"application/pdf": "docling"})
    # docling 未安装时应抛 RouterConfigError
    with pytest.raises(RouterConfigError):
        router.get_parser("application/pdf")
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `pytest tests/unit/test_parser_router.py -v`
Expected: FAIL

- [ ] **Step 3: 写 `src/kb_service/parsing/router.py`**

```python
"""Parser router: pick a parser name from MIME type using glob rules.

Rules are matched in insertion order; first match wins. Unknown MIMEs fall
back to ``default``. ``get_parser`` instantiates the actual Parser — raises
``RouterConfigError`` if the chosen parser's deps are not installed (e.g.
docling).
"""

import fnmatch
from typing import Protocol

from kb_service.parsing.base import Parser


class RouterConfigError(Exception):
    """Raised when the chosen parser cannot be instantiated (missing deps)."""


class ParserRouter:
    def __init__(self, *, default: str, rules: dict[str, str]) -> None:
        self._default = default
        # 保留顺序的规则列表
        self._rules: list[tuple[str, str]] = list(rules.items())

    def pick(self, mime_type: str) -> str:
        for pattern, parser in self._rules:
            if fnmatch.fnmatchcase(mime_type.lower(), pattern.lower()):
                return parser
        return self._default

    def get_parser(self, mime_type: str) -> Parser:
        name = self.pick(mime_type)
        if name == "markitdown":
            from kb_service.parsing.markitdown_parser import MarkItDownParser
            return MarkItDownParser()
        if name == "docling":
            try:
                from kb_service.parsing.docling_parser import DoclingParser
                return DoclingParser()
            except ImportError as e:
                raise RouterConfigError(
                    "docling extras not installed. Run: uv pip install -e '.[docling]'"
                ) from e
        raise RouterConfigError(f"unknown parser: {name}")


def load_router_from_yaml(path: str) -> ParserRouter:
    """Build a router from config/system.yaml's ``parser_routing`` section."""
    import yaml

    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    section = cfg.get("parser_routing", {})
    default = section.get("default", "markitdown")
    raw_rules = section.get("rules", []) or []
    # raw_rules 可能是 [{"mime": [...], "parser": "..."}] 或 dict
    rules: dict[str, str] = {}
    if isinstance(raw_rules, dict):
        rules = dict(raw_rules)
    else:
        for entry in raw_rules:
            mimes = entry.get("mime") or entry.get("mimes") or []
            if isinstance(mimes, str):
                mimes = [mimes]
            for m in mimes:
                rules[m] = entry["parser"]
    return ParserRouter(default=default, rules=rules)
```

- [ ] **Step 4: 更新 `config/system.yaml`**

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
```

- [ ] **Step 5: 运行测试，确认通过**

Run: `pytest tests/unit/test_parser_router.py -v`
Expected: 6 passed

- [ ] **Step 6: Commit**

```bash
git add src/kb_service/parsing/router.py config/system.yaml tests/unit/test_parser_router.py
git commit -m "feat(parsing): mime-based parser router with yaml config loader"
```

---

## Task 12: DoclingParser 占位实现（不依赖 docling 包）

**Files:**
- Create: `src/kb_service/parsing/docling_parser.py`
- Create: `tests/integration/test_docling_parser.py`

> **说明：** 实际 docling 集成测试需要下载 GB 级模型，标记 `slow` 默认跳过。代码实现保证 docling **未安装时**优雅 ImportError，已安装时正常解析。

- [ ] **Step 1: 写 `src/kb_service/parsing/docling_parser.py`**

```python
"""Docling-backed parser for PDF (layout-aware).

Heavy dependency (~2GB models on first run). Import-time guard lets the rest
of the package work without docling installed.
"""

from kb_service.parsing.base import ParseResult

try:
    from docling.document_converter import DocumentConverter  # type: ignore

    _HAS_DOCLING = True
except ImportError:
    _HAS_DOCLING = False

_SUPPORTED = {"application/pdf"}


class DoclingParser:
    name = "docling"

    def __init__(self) -> None:
        if not _HAS_DOCLING:
            raise ImportError(
                "docling is not installed. Install with: uv pip install -e '.[docling]'"
            )
        # 单例 converter 内部缓存模型，避免每次 parse 都重新加载
        self._converter = DocumentConverter()

    def supported_mimes(self) -> set[str]:
        return set(_SUPPORTED)

    def parse(self, data: bytes, *, filename: str, mime_type: str) -> ParseResult:
        # docling 接受文件路径，需要落盘
        import tempfile
        from pathlib import Path

        suffix = Path(filename).suffix or ".pdf"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
            tf.write(data)
            tmp_path = Path(tf.name)
        try:
            result = self._converter.convert(tmp_path)
            markdown = result.document.export_to_markdown()
        finally:
            tmp_path.unlink(missing_ok=True)

        return ParseResult(
            markdown=markdown,
            parser=self.name,
            metadata={"source_filename": filename, "source_mime": mime_type},
        )
```

- [ ] **Step 2: 写集成测试 `tests/integration/test_docling_parser.py`**

```python
"""Docling parser tests.

Marked ``slow`` — requires docling extras + first-run model download.
Deselected by default; run with: pytest -m slow
"""

import pytest

slow = pytest.mark.slow

# 默认跳过：CI 上不下载大模型
pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        True,  # 改为 False 以启用真实 docling 测试
        reason="docling tests require manual opt-in (heavy model download)",
    ),
]


def test_docling_parser_import_or_skip():
    try:
        from kb_service.parsing.docling_parser import DoclingParser
    except ImportError:
        pytest.skip("docling not installed")
    # 如果 docling 已装且启用，构造 parser；否则 skip 已在上面
    DoclingParser()
```

- [ ] **Step 3: 在 `pyproject.toml` 注册 `slow` marker**

修改 `[tool.pytest.ini_options]`：

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
asyncio_default_test_loop_scope = "function"
testpaths = ["tests"]
addopts = "-ra --strict-markers -m 'not slow'"
markers = [
    "integration: requires testcontainers postgres",
    "slow: requires heavy deps (e.g. docling model download)",
]
```

- [ ] **Step 4: 运行全部测试（slow 默认跳过）**

Run: `pytest -v`
Expected: 所有非 slow 测试通过；docling 测试被跳过

- [ ] **Step 5: Commit**

```bash
git add src/kb_service/parsing/docling_parser.py tests/integration/test_docling_parser.py pyproject.toml
git commit -m "feat(parsing): docling pdf parser (import-guarded, slow test)"
```

---

## Task 13: 端到端集成测试（解析 + 切分）

**Files:**
- Create: `tests/integration/test_parse_and_chunk.py`

- [ ] **Step 1: 写 `tests/integration/test_parse_and_chunk.py`**

```python
"""End-to-end: parse office docs then chunk them.

Verifies that parsing → chunking dataclasses flow correctly.
"""

import pytest

from kb_service.chunking.factory import build_chunker
from kb_service.parsing.markitdown_parser import MarkItDownParser
from kb_service.schemas.config import (
    ChunkingConfig,
    FixedChunking,
    StructuralChunking,
)
from tests.fixtures.gen_office_fixtures import gen_docx, gen_xlsx


@pytest.mark.integration
def test_parse_docx_then_chunk_structural(tmp_path):
    # 1. 生成 docx
    p = tmp_path / "t.docx"
    gen_docx(p, title="线性代数", body="线性代数研究向量空间与线性映射。" * 50)

    # 2. 解析
    parser = MarkItDownParser()
    result = parser.parse(
        p.read_bytes(),
        filename="t.docx",
        mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    assert "线性代数" in result.markdown

    # 3. 切分（structural）
    cfg = ChunkingConfig(
        strategy="structural",
        structural=StructuralChunking(
            min_heading_level=1,
            max_heading_level=4,
            max_tokens_per_chunk=200,
            fallback_strategy="fixed",
            fallback=FixedChunking(chunk_size_tokens=100, overlap_tokens=20, split_by="token"),
        ),
    )
    chunker = build_chunker(cfg)
    chunks = chunker.chunk(result.markdown, source_mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert len(chunks) >= 1
    # 至少一个 chunk 含 section_path
    assert any(c.section_path for c in chunks)
    # 所有 ordinal 连续
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))


@pytest.mark.integration
def test_parse_xlsx_then_chunk_by_type(tmp_path):
    p = tmp_path / "t.xlsx"
    gen_xlsx(p)

    parser = MarkItDownParser()
    result = parser.parse(
        p.read_bytes(),
        filename="t.xlsx",
        mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    cfg = ChunkingConfig(
        strategy="by_type",
        by_type={
            "xlsx": ChunkingConfig(
                strategy="structural",
                structural=StructuralChunking(
                    min_heading_level=1, max_heading_level=4, max_tokens_per_chunk=200,
                    fallback_strategy="fixed",
                    fallback=FixedChunking(chunk_size_tokens=100, overlap_tokens=10, split_by="token"),
                ),
            ),
        },
    )
    chunker = build_chunker(cfg)
    chunks = chunker.chunk(result.markdown, source_mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert len(chunks) >= 1
    # 内容应该在某个 chunk 里出现
    assert any("张三" in c.content or "学号" in c.content for c in chunks)
```

- [ ] **Step 2: 运行测试，确认通过**

Run: `pytest tests/integration/test_parse_and_chunk.py -v`
Expected: 2 passed

- [ ] **Step 3: Commit**

```bash
git add tests/integration/test_parse_and_chunk.py
git commit -m "test: end-to-end parse office docs then chunk via factory"
```

---

## Phase 2 完成标准（DoD）

- [ ] 13 个 Task 全部 commit
- [ ] `pytest -v` 全绿（unit + integration，slow 默认跳过）
- [ ] `LocalStorage` / `Parser` / `Chunker` 三个 Protocol 可独立实例化、不依赖 FastAPI/SQLAlchemy
- [ ] docling 未安装时 graceful ImportError；安装后可启用 slow 测试
- [ ] 三种切分策略可由 `build_chunker(ChunkingConfig)` 直接构造
- [ ] MarkItDown 解析 docx/pptx/xlsx/txt 端到端跑通

## Phase 2 不做的事（留给后续 Phase）

- 异步入库流水线 → Phase 3
- 触发解析的 HTTP API → Phase 3
- 把 Chunk 写入 chunk 表 → Phase 3
- docling 模型加载优化（缓存路径、模型选择）→ 视实际性能再说

---

## Self-Review

**1. Spec 覆盖检查：**
- §1.3 docling + MarkItDown 双栈 → Task 10/12 ✓
- §3.1 STAGE 1 解析 → Task 9/10/11/12（逻辑层完成；Stage 触发留 Phase 3）✓
- §3.1 STAGE 2 切分 → Task 5/6/7 ✓
- §4.2 切分配置 schema → 复用 Phase 1 已建的 `ChunkingConfig`（Task 5/6/7 引用）✓
- §4.5 解析路由 yaml → Task 11 ✓

**Phase 2 范围内未覆盖（合理）：**
- HTTP 上传 API → Phase 3
- 异步任务调度 → Phase 3
- 真实 PDF 解析测试 → 默认 slow 跳过（Task 12）

**2. Placeholder 扫描：**无 TBD/TODO；所有 step 都有完整代码。

**3. 类型一致性：**
- `Chunk` 数据类字段在 Task 5/6/7 中一致使用 ✓
- `ChunkingConfig` 由 Phase 1 的 `kb_service.schemas.config` 导入，未重新定义 ✓
- `ParseResult` 字段在 Task 9/10/12 一致 ✓
- `Parser.name` 属性 / `supported_mimes()` / `parse()` 签名三个 Parser 实现都遵守 ✓
- `Chunker.chunk(markdown, *, source_mime)` 签名在所有 chunker 实现中一致 ✓
