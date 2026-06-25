"""Generate small Office fixtures on demand for parser tests.

Avoids committing binary blobs to git. Run from tests; outputs go to tmp_path.
"""

from pathlib import Path


def gen_docx(path: Path, title: str = "测试文档", body: str = "这是测试正文。") -> Path:
    from docx import Document
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(body)
    doc.save(path)
    return path


def gen_pptx(path: Path) -> Path:
    from pptx import Presentation
    prs = Presentation()
    for i, (title, body) in enumerate([("第一页", "第一页内容"), ("第二页", "第二页内容")]):
        slide = prs.slides.add_slide(prs.slide_layouts[0])
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
    prs.save(path)
    return path


def gen_xlsx(path: Path) -> Path:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(["姓名", "学号", "成绩"])
    ws.append(["张三", "001", 95])
    ws.append(["李四", "002", 88])
    wb.save(path)
    return path
