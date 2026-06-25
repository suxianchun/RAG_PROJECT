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
