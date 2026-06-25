"""Docling parser tests.

Marked ``slow`` — requires docling extras + first-run model download.
Deselected by default; run with: pytest -m slow
"""

import pytest

# 默认跳过：CI 上不下载大模型
pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        True,  # 改为 False 以启用真实 docling 测试
        reason="docling tests require manual opt-in (heavy model download)",
    ),
]


def test_docling_parser_import_or_skip():
    try:
        from kb_service.parsing.docling_parser import DoclingParser
    except ImportError:
        pytest.skip("docling not installed")
    # 如果 docling 已装且启用，构造 parser；否则 skip 已在上面
    DoclingParser()
