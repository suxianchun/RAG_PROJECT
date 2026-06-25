"""Document upload / list / detail / delete endpoints.

Routes only catch boundary conditions; downstream parser/chunker failures
surface as HTTP 200 with status=failed (spec §5.2).
"""

import json
import mimetypes
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from kb_service.api.deps import get_document_service, get_session, get_settings
from kb_service.schemas.document import (
    DocumentListItem,
    DocumentListResponse,
    DocumentRead,
    UploadResponse,
)
from kb_service.services.document_service import DocumentService

router = APIRouter(tags=["documents"])


def _guess_mime(filename: str, provided_content_type: str | None) -> str:
    """Provided Content-Type wins; otherwise infer from filename."""
    if provided_content_type and provided_content_type.startswith(("application/", "text/")):
        return provided_content_type.split(";")[0].strip().lower()
    guess, _ = mimetypes.guess_type(filename)
    return (guess or "application/octet-stream").lower()


@router.post("/kb/{kb_id}/documents", response_model=UploadResponse, status_code=200)
async def upload_document(
    kb_id: UUID,
    file: UploadFile = File(...),
    metadata: str | None = Form(default=None),
    service: DocumentService = Depends(get_document_service),
    settings=Depends(get_settings),
):
    # 1. 读 bytes
    content = await file.read()
    # 2. 大小校验
    max_bytes = settings.upload_max_file_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail=f"file exceeds {settings.upload_max_file_size_mb}MB")
    # 3. MIME 推断 + 白名单校验
    mime = _guess_mime(file.filename or "unknown", file.content_type)
    if mime not in settings.upload_allowed_mimes:
        raise HTTPException(status_code=400, detail=f"unsupported mime type: {mime}")
    # 4. metadata JSON 解析
    meta_dict = {}
    if metadata:
        try:
            meta_dict = json.loads(metadata)
            if not isinstance(meta_dict, dict):
                raise ValueError
        except (json.JSONDecodeError, ValueError):
            raise HTTPException(status_code=422, detail="metadata must be a JSON object")

    result = await service.upload(
        kb_id=kb_id,
        filename=file.filename or "unknown",
        content=content,
        mime_type=mime,
        metadata=meta_dict,
    )
    return UploadResponse(
        document_id=result.document_id,
        status=result.status,
        is_duplicate=result.is_duplicate,
        chunks_created=result.chunks_created,
        error=result.error,
    )


@router.get("/kb/{kb_id}/documents", response_model=DocumentListResponse)
async def list_documents(
    kb_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: DocumentService = Depends(get_document_service),
):
    items_raw, total = await service.list_by_kb(kb_id, limit=limit, offset=offset)
    items = [
        DocumentListItem(
            id=doc.id,
            original_filename=doc.original_filename,
            mime_type=doc.mime_type,
            size_bytes=doc.size_bytes,
            parser_status=doc.parser_status,
            chunks_count=chunks_count,
            created_at=doc.created_at,
        )
        for doc, chunks_count in items_raw
    ]
    return DocumentListResponse(items=items, total=total)


@router.get("/documents/{doc_id}", response_model=DocumentRead)
async def get_document(
    doc_id: UUID,
    service: DocumentService = Depends(get_document_service),
):
    result = await service.get(doc_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"document not found: {doc_id}")
    doc, chunks_count = result
    data = {
        "id": doc.id,
        "kb_id": doc.kb_id,
        "original_filename": doc.original_filename,
        "mime_type": doc.mime_type,
        "size_bytes": doc.size_bytes,
        "content_hash": doc.content_hash,
        "parser": doc.parser,
        "parser_status": doc.parser_status,
        "parser_error": doc.parser_error,
        "parsed_markdown_path": doc.parsed_markdown_path,
        "chunks_count": chunks_count,
        "metadata_": doc.metadata_,
        "version": doc.version,
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
    }
    return DocumentRead(**data)


@router.delete("/documents/{doc_id}", status_code=204)
async def delete_document(
    doc_id: UUID,
    service: DocumentService = Depends(get_document_service),
):
    await service.delete(doc_id)
    # 幂等：不存在也返回 204
