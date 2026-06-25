"""Docling-backed parser for PDF (layout-aware).

Heavy dependency (~2GB models on first run). Import-time guard lets the rest
of the package work without docling installed.
"""

from kb_service.parsing.base import ParseResult

try:
    from docling.document_converter import DocumentConverter  # type: ignore

    _HAS_DOCLING = True
except ImportError:
    _HAS_DOCLING = False

_SUPPORTED = {"application/pdf"}


class DoclingParser:
    name = "docling"

    def __init__(self) -> None:
        if not _HAS_DOCLING:
            raise ImportError(
                "docling is not installed. Install with: uv pip install -e '.[docling]'"
            )
        # 单例 converter 内部缓存模型，避免每次 parse 都重新加载
        self._converter = DocumentConverter()

    def supported_mimes(self) -> set[str]:
        return set(_SUPPORTED)

    def parse(self, data: bytes, *, filename: str, mime_type: str) -> ParseResult:
        # docling 接受文件路径，需要落盘
        import tempfile
        from pathlib import Path

        suffix = Path(filename).suffix or ".pdf"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
            tf.write(data)
            tmp_path = Path(tf.name)
        try:
            result = self._converter.convert(tmp_path)
            markdown = result.document.export_to_markdown()
        finally:
            tmp_path.unlink(missing_ok=True)

        return ParseResult(
            markdown=markdown,
            parser=self.name,
            metadata={"source_filename": filename, "source_mime": mime_type},
        )
