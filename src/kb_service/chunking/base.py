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
