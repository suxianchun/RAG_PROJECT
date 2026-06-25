from kb_service.chunking.markdown_utils import Heading, parse_sections


def test_parse_sections_basic():
    md = """# 第一章

正文 A

## 1.1 节

正文 B

## 1.2 节

正文 C

# 第二章

正文 D
"""
    sections = parse_sections(md)
    assert len(sections) == 4
    assert sections[0].heading.level == 1
    assert sections[0].heading.title == "第一章"
    assert "正文 A" in sections[0].body
    assert sections[1].heading.title == "1.1 节"
    assert sections[1].heading.level == 2
    assert sections[3].heading.title == "第二章"


def test_parse_sections_no_headings():
    md = "纯文本无标题"
    sections = parse_sections(md)
    assert len(sections) == 1
    assert sections[0].heading is None
    assert sections[0].body == "纯文本无标题"


def test_parse_sections_skips_code_fence_hashes():
    md = """# 标题

```python
# 这不是标题，是注释
x = 1
```

正文"""
    sections = parse_sections(md)
    # 只有一个真正的标题
    heading_titles = [s.heading.title for s in sections if s.heading]
    assert heading_titles == ["标题"]


def test_section_path_builder():
    from kb_service.chunking.markdown_utils import build_section_path

    headings = [
        Heading(level=1, title="第一章", line=1),
        Heading(level=2, title="1.1 节", line=5),
        Heading(level=3, title="1.1.1 小节", line=10),
        Heading(level=2, title="1.2 节", line=20),
    ]
    paths = [build_section_path(headings[: i + 1]) for i in range(len(headings))]
    assert paths[0] == "第一章"
    assert paths[1] == "第一章 > 1.1 节"
    assert paths[2] == "第一章 > 1.1 节 > 1.1.1 小节"
    assert paths[3] == "第一章 > 1.2 节"
