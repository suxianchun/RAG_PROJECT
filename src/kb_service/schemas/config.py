"""Pydantic schemas for chunking / search / rag configs.

These validate user-supplied config payloads. Use ``model_dump(mode="json")``
to get JSON-compatible dicts before storing in JSONB columns.
"""

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class FixedChunking(BaseModel):
    chunk_size_tokens: int = Field(ge=50, le=8000)
    overlap_tokens: int = Field(ge=0, le=2000)
    split_by: Literal["char", "sentence", "token"] = "token"


class StructuralChunking(BaseModel):
    min_heading_level: int = Field(ge=1, le=6)
    max_heading_level: int = Field(ge=1, le=6)
    max_tokens_per_chunk: int = Field(ge=100, le=8000)
    fallback_strategy: Literal["fixed"] = "fixed"
    fallback: FixedChunking


class SlideChunking(BaseModel):
    max_slides_per_chunk: int = Field(ge=1, le=50, default=3)


class RowChunking(BaseModel):
    max_rows_per_chunk: int = Field(ge=1, le=5000, default=50)


class ChunkingConfig(BaseModel):
    """Chunking strategy selector.

    Exactly one of ``fixed`` / ``structural`` / ``by_type`` must be set,
    matching ``strategy``. ``by_type`` maps MIME-type keys (pdf, docx, ...)
    to nested ChunkingConfig instances.
    """

    strategy: Literal["fixed", "structural", "by_type"]
    fixed: FixedChunking | None = None
    structural: StructuralChunking | None = None
    by_type: dict[str, "ChunkingConfig"] | None = None

    @model_validator(mode="after")
    def _check_consistency(self):
        if self.strategy == "fixed" and self.fixed is None:
            raise ValueError("'fixed' field is required when strategy='fixed'")
        if self.strategy == "structural" and self.structural is None:
            raise ValueError("'structural' field is required when strategy='structural'")
        if self.strategy == "by_type" and (self.by_type is None or len(self.by_type) == 0):
            raise ValueError("'by_type' field is required when strategy='by_type'")
        return self


class RerankConfig(BaseModel):
    enabled: bool = True
    provider_id: str | None = None
    candidate_multiplier: int = Field(ge=1, le=10, default=3)

    @model_validator(mode="after")
    def _check_provider(self):
        if self.enabled and not self.provider_id:
            raise ValueError("rerank.provider_id is required when rerank.enabled is true")
        return self


class SearchConfig(BaseModel):
    top_k: int = Field(ge=1, le=100, default=10)
    over_fetch_multiplier: int = Field(ge=1, le=20, default=5)
    rerank: RerankConfig | None = None
    fusion_algorithm: Literal["rrf", "weighted"] = "rrf"
    rrf_k: int = Field(ge=1, le=200, default=60)
    enable_vector: bool = True
    enable_bm25: bool = True
    enable_filter: bool = True


class RefusalConfig(BaseModel):
    enabled: bool = True
    min_score_threshold: float = Field(ge=0.0, le=1.0, default=0.55)
    min_top_k_score_gap: float = Field(ge=0.0, le=1.0, default=0.15)
    custom_message: str = "抱歉，知识库内未找到与您问题相关的内容。"


class QueryRewriteConfig(BaseModel):
    enabled: bool = False
    num_queries: int = Field(ge=1, le=10, default=3)
    provider_id: str | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.enabled and not self.provider_id:
            raise ValueError("query_rewrite.provider_id required when enabled")
        return self


class GenerationConfig(BaseModel):
    provider_id: str
    temperature: float = Field(ge=0.0, le=2.0, default=0.2)
    max_tokens: int = Field(ge=1, le=8192, default=1024)
    stream: bool = True


class CitationConfig(BaseModel):
    style: Literal["numbered"] = "numbered"
    enforce_validation: bool = True


class RagConfig(BaseModel):
    query_rewrite: QueryRewriteConfig = Field(default_factory=QueryRewriteConfig)
    refusal: RefusalConfig = Field(default_factory=RefusalConfig)
    generation: GenerationConfig | None = None
    prompt_template_id: str | None = None
    citation: CitationConfig = Field(default_factory=CitationConfig)


# Resolve forward references for recursive ChunkingConfig
ChunkingConfig.model_rebuild()
