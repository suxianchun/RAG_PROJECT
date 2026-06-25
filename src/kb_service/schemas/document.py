"""Pydantic schemas for Document endpoints."""
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class UploadResponse(BaseModel):
    document_id: UUID
    status: str  # "chunked" | "failed" | "pending" | "parsing"
    is_duplicate: bool = False
    chunks_created: int = 0
    error: str | None = None


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    kb_id: UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    content_hash: str
    parser: str | None = None
    parser_status: str
    parser_error: str | None = None
    parsed_markdown_path: str | None = None
    chunks_count: int = 0
    metadata_: dict[str, Any] = Field(default_factory=dict, alias="metadata_")
    version: int
    created_at: datetime
    updated_at: datetime


class DocumentListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    parser_status: str
    chunks_count: int = 0
    created_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentListItem]
    total: int
