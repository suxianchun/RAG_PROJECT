"""FastAPI dependencies.

``get_session`` reads ``request.app.state.session_factory`` which is set in
``main.create_app``. This keeps the dependency signature simple and avoids
parameter-style injection that FastAPI cannot resolve.
"""

from collections.abc import AsyncIterator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.repos.chunk_repo import ChunkRepo
from kb_service.repos.document_repo import DocumentRepo
from kb_service.repos.ingest_task_repo import IngestTaskRepo
from kb_service.repos.kb_repo import KbRepo
from kb_service.services.document_service import DocumentService
from kb_service.services.ingestion_service import IngestionService
from kb_service.storage.base import Storage


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    async with factory() as s:
        yield s


def get_storage(request: Request) -> Storage:
    return request.app.state.storage


def get_settings(request: Request):
    return request.app.state.settings


def get_document_service(
    session: AsyncSession = Depends(get_session),
    storage: Storage = Depends(get_storage),
    settings=Depends(get_settings),
) -> DocumentService:
    doc_repo = DocumentRepo(session)
    kb_repo = KbRepo(session)
    chunk_repo = ChunkRepo(session)
    task_repo = IngestTaskRepo(session)
    # 构造 ParserRouter（每次请求一次；轻量）
    from kb_service.parsing.router import ParserRouter
    parser_router = ParserRouter(
        default="markitdown",
        rules={
            "application/pdf": "docling",
            "application/msword": "docling",
            "application/vnd.openxmlformats-officedocument.*": "markitdown",
            "text/*": "markitdown",
        },
    )
    ingestion = IngestionService(
        session=session,
        storage=storage,
        parser_router=parser_router,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        task_repo=task_repo,
        system_default_config=settings.default_chunking_config,
    )
    return DocumentService(
        session=session,
        storage=storage,
        doc_repo=doc_repo,
        kb_repo=kb_repo,
        chunk_repo=chunk_repo,
        ingestion=ingestion,
    )
