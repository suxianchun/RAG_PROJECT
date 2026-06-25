import pytest

from kb_service.chunking.factory import build_chunker
from kb_service.schemas.config import (
    ChunkingConfig,
    FixedChunking,
    StructuralChunking,
)


def test_factory_builds_fixed():
    cfg = ChunkingConfig(strategy="fixed", fixed=FixedChunking(chunk_size_tokens=100, overlap_tokens=10))
    c = build_chunker(cfg)
    assert hasattr(c, "chunk")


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


def test_factory_unknown_strategy_raises():
    cfg = ChunkingConfig.model_construct(strategy="weird")
    with pytest.raises(ValueError):
        build_chunker(cfg)
