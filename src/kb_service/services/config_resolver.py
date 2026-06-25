"""ChunkingConfig priority resolver.

Order (high → low):
    1. document.chunking_config_override
    2. knowledge_base.default_chunking_config
    3. system default (from Settings.default_chunking_config)
"""
from typing import Any

from kb_service.schemas.config import ChunkingConfig


def resolve_chunking_config(
    doc_override: dict[str, Any] | None,
    kb_default: dict[str, Any] | None,
    system_default: dict[str, Any] | None,
) -> ChunkingConfig:
    source = doc_override or kb_default or system_default or {}
    if not source:
        raise ValueError("no chunking config available at any layer")
    return ChunkingConfig.model_validate(source)
