"""MarkItDown-backed parser for Office docs and plain text.

MarkItDown converts docx/pptx/xlsx/html/txt to markdown using pure-python
libraries — no model downloads, no GPU. The right default for everything
except PDF (which needs docling for layout-aware parsing).
"""

import io

from markitdown import MarkItDown

from kb_service.parsing.base import ParseResult

_SUPPORTED = {
    "text/plain",
    "text/markdown",
    "text/html",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


class MarkItDownParser:
    name = "markitdown"

    def __init__(self) -> None:
        self._md = MarkItDown()

    def supported_mimes(self) -> set[str]:
        return set(_SUPPORTED)

    def parse(self, data: bytes, *, filename: str, mime_type: str) -> ParseResult:
        # MarkItDown 接受文件流；用 BytesIO 包装
        stream = io.BytesIO(data)
        result = self._md.convert_stream(stream)
        return ParseResult(
            markdown=result.text_content,
            parser=self.name,
            metadata={"source_filename": filename, "source_mime": mime_type},
        )
