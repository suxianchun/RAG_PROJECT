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
    # chunk_size=50 (schema min)；用足够长的文本触发多次切分
    chunker = FixedChunker(_cfg(chunk_size_tokens=50, overlap_tokens=5))
    text = " ".join(["word"] * 500)  # 远超 50 tokens
    chunks = chunker.chunk(text, source_mime="text/plain")
    assert len(chunks) > 5
    # 序号连续
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))


def test_fixed_chunker_empty_text_returns_empty():
    chunker = FixedChunker(_cfg())
    assert chunker.chunk("", source_mime="text/plain") == []


def test_fixed_chunker_token_count_within_budget():
    chunker = FixedChunker(_cfg(chunk_size_tokens=50, overlap_tokens=0))
    text = " ".join(["word"] * 200)
    chunks = chunker.chunk(text, source_mime="text/plain")
    # 每段（最后一段除外）≤ 50 tokens + 一点容差（pack 单位合并）
    for c in chunks[:-1]:
        assert c.token_count <= 60


def test_chunk_dataclass_fields():
    c = Chunk(content="x", ordinal=0, section_path="A > B", token_count=1, metadata={"page": 1})
    assert c.content == "x"
    assert c.metadata == {"page": 1}
