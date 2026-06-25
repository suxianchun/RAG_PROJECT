import pytest

from kb_service.parsing.markitdown_parser import MarkItDownParser
from tests.fixtures.gen_office_fixtures import gen_docx, gen_pptx, gen_xlsx


@pytest.fixture
def parser():
    return MarkItDownParser()


def test_supports_office_mimes(parser):
    mimes = parser.supported_mimes()
    assert "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in mimes
    assert "text/plain" in mimes


def test_parse_txt(parser):
    result = parser.parse(b"hello world", filename="x.txt", mime_type="text/plain")
    assert "hello world" in result.markdown
    assert result.parser == "markitdown"


def test_parse_docx(parser, tmp_path):
    p = gen_docx(tmp_path / "t.docx", title="标题", body="正文段落")
    result = parser.parse(p.read_bytes(), filename="t.docx",
                          mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert "标题" in result.markdown
    assert "正文段落" in result.markdown
    assert result.parser == "markitdown"


def test_parse_pptx(parser, tmp_path):
    p = gen_pptx(tmp_path / "t.pptx")
    result = parser.parse(p.read_bytes(), filename="t.pptx",
                          mime_type="application/vnd.openxmlformats-officedocument.presentationml.presentation")
    assert "第一页" in result.markdown
    assert "第二页" in result.markdown


def test_parse_xlsx(parser, tmp_path):
    p = gen_xlsx(tmp_path / "t.xlsx")
    result = parser.parse(p.read_bytes(), filename="t.xlsx",
                          mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert "张三" in result.markdown
    assert "学号" in result.markdown
