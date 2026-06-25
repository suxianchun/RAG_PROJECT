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
