import pytest
from pydantic import ValidationError

from kb_service.schemas.config import (
    ChunkingConfig,
    RagConfig,
    SearchConfig,
)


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
            "pdf": {
                "strategy": "structural",
                "structural": {
                    "min_heading_level": 1,
                    "max_heading_level": 4,
                    "max_tokens_per_chunk": 800,
                    "fallback_strategy": "fixed",
                    "fallback": {"chunk_size_tokens": 500, "overlap_tokens": 50, "split_by": "token"},
                },
            },
        },
    )
    assert c.by_type["pdf"].strategy == "structural"


def test_invalid_strategy():
    with pytest.raises(ValidationError):
        ChunkingConfig(strategy="semantic")  # type: ignore[arg-type]


def test_top_k_validation():
    with pytest.raises(ValidationError):
        SearchConfig(top_k=0)
    with pytest.raises(ValidationError):
        SearchConfig(top_k=101)
    ok = SearchConfig(top_k=50)
    assert ok.top_k == 50


def test_rerank_requires_provider_id_when_enabled():
    with pytest.raises(ValidationError):
        SearchConfig(rerank={"enabled": True})
    ok = SearchConfig(rerank={"enabled": True, "provider_id": "abc-123"})
    assert ok.rerank.provider_id == "abc-123"


def test_rag_default_refusal():
    rag = RagConfig()
    assert rag.refusal.enabled is True
    assert rag.refusal.min_score_threshold == 0.55
