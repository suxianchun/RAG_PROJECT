import pytest


@pytest.mark.integration
@pytest.mark.asyncio
async def test_create_kb_via_api(client):
    resp = await client.post("/kb", json={"name": "数学教研室", "description": "数学教学"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["name"] == "数学教研室"
    assert "id" in data
    assert data["default_chunking_config"] == {}


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_kb_via_api(client):
    create = await client.post("/kb", json={"name": "KB-X"})
    kb_id = create.json()["id"]
    resp = await client.get(f"/kb/{kb_id}")
    assert resp.status_code == 200
    assert resp.json()["name"] == "KB-X"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_list_kbs_via_api(client):
    await client.post("/kb", json={"name": "L1"})
    await client.post("/kb", json={"name": "L2"})
    resp = await client.get("/kb?limit=10")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
    assert len(resp.json()) >= 2


@pytest.mark.integration
@pytest.mark.asyncio
async def test_update_kb_via_api(client):
    create = await client.post("/kb", json={"name": "U1"})
    kb_id = create.json()["id"]
    resp = await client.patch(f"/kb/{kb_id}", json={"name": "U1-modified"})
    assert resp.status_code == 200
    assert resp.json()["name"] == "U1-modified"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_delete_kb_via_api(client):
    create = await client.post("/kb", json={"name": "D1"})
    kb_id = create.json()["id"]
    resp = await client.delete(f"/kb/{kb_id}")
    assert resp.status_code == 204
    get = await client.get(f"/kb/{kb_id}")
    assert get.status_code == 404


@pytest.mark.integration
@pytest.mark.asyncio
async def test_get_unknown_kb_returns_404(client):
    resp = await client.get("/kb/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404
    body = resp.json()
    assert "error" in body
    assert body["error"]["code"] == "not_found"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_invalid_chunking_config_returns_422(client):
    resp = await client.post(
        "/kb",
        json={
            "name": "bad",
            "default_chunking_config": {"strategy": "fixed"},  # 缺 fixed 字段
        },
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"
