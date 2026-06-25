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
