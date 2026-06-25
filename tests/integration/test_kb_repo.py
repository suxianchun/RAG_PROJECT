import pytest

from kb_service.repos.kb_repo import KbRepo
from kb_service.schemas.kb import KnowledgeBaseCreate


@pytest.mark.integration
@pytest.mark.asyncio
async def test_create_and_get_kb(db_session):
    repo = KbRepo(db_session)
    kb = await repo.create(KnowledgeBaseCreate(name="数学教研室", description="test"))
    fetched = await repo.get(kb.id)
    assert fetched is not None
    assert fetched.name == "数学教研室"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_list_kbs(db_session):
    repo = KbRepo(db_session)
    await repo.create(KnowledgeBaseCreate(name="KB-A"))
    await repo.create(KnowledgeBaseCreate(name="KB-B"))
    kbs = await repo.list(limit=10, offset=0)
    names = {k.name for k in kbs}
    assert {"KB-A", "KB-B"} <= names


@pytest.mark.integration
@pytest.mark.asyncio
async def test_update_kb(db_session):
    repo = KbRepo(db_session)
    kb = await repo.create(KnowledgeBaseCreate(name="原"))
    updated = await repo.update(kb.id, {"name": "改后"})
    assert updated.name == "改后"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_delete_kb(db_session):
    repo = KbRepo(db_session)
    kb = await repo.create(KnowledgeBaseCreate(name="删我"))
    await repo.delete(kb.id)
    assert await repo.get(kb.id) is None
