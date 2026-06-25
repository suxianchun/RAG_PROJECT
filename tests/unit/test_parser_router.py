import pytest

from kb_service.parsing.router import ParserRouter, RouterConfigError


def test_router_routes_pdf_to_docling():
    router = ParserRouter(default="markitdown", rules={
        "application/pdf": "docling",
        "application/vnd.openxmlformats-officedocument.*": "markitdown",
    })
    name = router.pick("application/pdf")
    assert name == "docling"


def test_router_routes_docx_to_markitdown():
    router = ParserRouter(default="markitdown", rules={
        "application/pdf": "docling",
        "application/vnd.openxmlformats-officedocument.*": "markitdown",
    })
    assert router.pick("application/vnd.openxmlformats-officedocument.wordprocessingml.document") == "markitdown"


def test_router_unknown_mime_uses_default():
    router = ParserRouter(default="markitdown", rules={
        "application/pdf": "docling",
    })
    assert router.pick("image/png") == "markitdown"


def test_router_glob_pattern_matches():
    router = ParserRouter(default="markitdown", rules={
        "text/*": "markitdown",
    })
    assert router.pick("text/html") == "markitdown"
    assert router.pick("text/csv") == "markitdown"


def test_router_get_parser_returns_instance():
    router = ParserRouter(default="markitdown", rules={})
    p = router.get_parser("text/plain")
    assert hasattr(p, "parse")
    assert p.name == "markitdown"


def test_router_get_unavailable_parser_raises():
    router = ParserRouter(default="markitdown", rules={"application/pdf": "docling"})
    # docling 未安装时应抛 RouterConfigError
    with pytest.raises(RouterConfigError):
        router.get_parser("application/pdf")
