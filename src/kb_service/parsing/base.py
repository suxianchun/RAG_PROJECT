"""Parser interface + ParseResult.

A Parser takes raw bytes (+ optional source metadata) and returns markdown
plus optional parser-specific metadata (page count, OCR flags, etc.).
"""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ParseResult:
    markdown: str
    parser: str  # "docling" | "markitdown" | ...
    metadata: dict[str, Any] = field(default_factory=dict)


class Parser(Protocol):
    name: str

    def supported_mimes(self) -> set[str]:
        ...

    def parse(self, data: bytes, *, filename: str, mime_type: str) -> ParseResult:
        ...
