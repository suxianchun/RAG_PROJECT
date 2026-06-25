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
    chunker = StructuralChunker(_cfg(max_tokens_per_chunk=100))
    chunks = chunker.chunk(md, source_mime="text/markdown")
    assert len(chunks) > 1
    # 所有 chunk 都带 section_path（继承父标题）
    for c in chunks:
        assert c.section_path == "大节"


def test_structural_empty_text():
    chunker = StructuralChunker(_cfg())
    assert chunker.chunk("", source_mime="text/markdown") == []
