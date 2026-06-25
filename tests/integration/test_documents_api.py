"""End-to-end ingestion tests through the HTTP API.

Uses testcontainers PG + tmp LocalStorage. Model API (LLM/embedding) not
involved — Phase 3 stops at chunk insert.
"""

import uuid

import pytest

from tests.fixtures.gen_office_fixtures import gen_docx


@pytest.fixture
async def kb_id(client):
    """Create a KB and return its id."""
    resp = await client.post("/kb", json={"name": "测试 KB"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


@pytest.mark.integration
async def test_upload_txt_succeeds(client, kb_id):
    resp = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("hello.txt", "hello world\n第二行".encode("utf-8"), "text/plain")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "chunked"
    assert body["is_duplicate"] is False
    assert body["chunks_created"] >= 1
    assert body["error"] is None


@pytest.mark.integration
async def test_upload_docx_extracts_headings(client, kb_id, tmp_path):
    p = tmp_path / "t.docx"
    gen_docx(p, title="线性代数", body="线性代数研究向量空间。")
    resp = await client.post(
        f"/kb/{kb_id}/documents",
        files={
            "file": (
                "t.docx",
                p.read_bytes(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "chunked"
    assert body["chunks_created"] >= 1


@pytest.mark.integration
async def test_upload_duplicate_short_circuits(client, kb_id):
    content = b"same content for dedup test"
    r1 = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("a.txt", content, "text/plain")},
    )
    assert r1.status_code == 200
    first_id = r1.json()["document_id"]

    r2 = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("b.txt", content, "text/plain")},
    )
    assert r2.status_code == 200
    body = r2.json()
    assert body["is_duplicate"] is True
    assert body["document_id"] == first_id


@pytest.mark.integration
async def test_upload_to_missing_kb_returns_404(client):
    fake_id = str(uuid.uuid4())
    resp = await client.post(
        f"/kb/{fake_id}/documents",
        files={"file": ("x.txt", b"x", "text/plain")},
    )
    assert resp.status_code == 404


@pytest.mark.integration
async def test_upload_oversized_returns_413(client, kb_id, monkeypatch):
    # 直接 monkeypatch app.state.settings 的上限
    app = client._transport.app  # type: ignore
    monkeypatch.setattr(app.state.settings, "upload_max_file_size_mb", 0)
    resp = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("x.txt", b"toolarge", "text/plain")},
    )
    assert resp.status_code == 413


@pytest.mark.integration
async def test_upload_unsupported_mime_returns_400(client, kb_id):
    resp = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("x.bin", b"\x00\x01\x02", "application/octet-stream")},
    )
    assert resp.status_code == 400


@pytest.mark.integration
async def test_get_document_detail(client, kb_id):
    up = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("hello.txt", b"hello world content", "text/plain")},
    )
    doc_id = up.json()["document_id"]
    resp = await client.get(f"/documents/{doc_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == doc_id
    assert body["kb_id"] == kb_id
    assert body["parser_status"] == "chunked"
    assert body["chunks_count"] >= 1
    assert body["original_filename"] == "hello.txt"


@pytest.mark.integration
async def test_list_documents_pagination(client, kb_id):
    # 上传 3 个文件
    for i in range(3):
        await client.post(
            f"/kb/{kb_id}/documents",
            files={"file": (f"f{i}.txt", f"content {i}".encode(), "text/plain")},
        )
    resp = await client.get(f"/kb/{kb_id}/documents?limit=2&offset=0")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2


@pytest.mark.integration
async def test_delete_document_cascades(client, kb_id):
    up = await client.post(
        f"/kb/{kb_id}/documents",
        files={"file": ("del.txt", b"to be deleted", "text/plain")},
    )
    doc_id = up.json()["document_id"]
    # 删除
    d = await client.delete(f"/documents/{doc_id}")
    assert d.status_code == 204
    # 再 GET 应 404
    g = await client.get(f"/documents/{doc_id}")
    assert g.status_code == 404
    # 幂等：再删一次也 204
    d2 = await client.delete(f"/documents/{doc_id}")
    assert d2.status_code == 204
