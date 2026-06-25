"""Pydantic schemas for KnowledgeBase CRUD API."""
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from kb_service.schemas.config import ChunkingConfig, RagConfig, SearchConfig


class KnowledgeBaseBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    metadata_schema: dict[str, Any] = Field(default_factory=dict)


class KnowledgeBaseCreate(KnowledgeBaseBase):
    default_chunking_config: ChunkingConfig | None = None
    default_search_config: SearchConfig | None = None
    default_rag_config: RagConfig | None = None


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    default_chunking_config: ChunkingConfig | None = None
    default_search_config: SearchConfig | None = None
    default_rag_config: RagConfig | None = None
    metadata_schema: dict[str, Any] | None = None


class KnowledgeBaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    default_chunking_config: dict[str, Any]
    default_search_config: dict[str, Any]
    default_rag_config: dict[str, Any]
    metadata_schema: dict[str, Any]
    created_at: datetime
    updated_at: datetime
