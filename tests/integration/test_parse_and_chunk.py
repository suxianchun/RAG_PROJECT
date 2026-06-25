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
