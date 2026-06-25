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
