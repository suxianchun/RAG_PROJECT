"""Application settings loaded from environment / .env.

API keys follow the convention ``API_KEY_<PROVIDER>`` (e.g. ``API_KEY_DEEPSEEK``)
and are collected into ``settings.api_keys`` as a lowercase-keyed dict. The actual
key values never enter the database — DB rows store only the reference name.
"""

import os

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 必填
    database_url: str = Field(...)
    valkey_url: str = Field(...)

    # 可选
    app_name: str = "kb-service"
    log_level: str = "INFO"
    api_keys_reload_seconds: int = 60

    # 上传限制（Phase 3）
    upload_max_file_size_mb: int = 50
    upload_allowed_mimes: list[str] = Field(
        default_factory=lambda: [
            "application/pdf",
            "application/msword",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "text/plain",
            "text/markdown",
        ]
    )
    # 系统级默认切分配置（被 KB 默认 / doc override 覆盖）
    default_chunking_config: dict = Field(
        default_factory=lambda: {
            "strategy": "structural",
            "structural": {
                "min_heading_level": 1,
                "max_heading_level": 4,
                "max_tokens_per_chunk": 800,
                "fallback_strategy": "fixed",
                "fallback": {
                    "chunk_size_tokens": 500,
                    "overlap_tokens": 50,
                    "split_by": "token",
                },
            },
        }
    )

    # 由 API_KEY_<PROVIDER> 自动收集（model_validator 填充）
    api_keys: dict[str, str] = Field(default_factory=dict, exclude=True)

    def __init__(self, **values):
        super().__init__(**values)
        # 收集所有 API_KEY_<NAME> 环境变量（运行时热加载的基础）
        self._reload_api_keys()

    def _reload_api_keys(self) -> None:
        keys: dict[str, str] = {}
        for k, v in os.environ.items():
            if k.startswith("API_KEY_"):
                provider = k[len("API_KEY_"):].lower()
                if v:
                    keys[provider] = v
        # 也支持构造时显式传入 api_keys
        existing = dict(self.api_keys)
        existing.update(keys)
        object.__setattr__(self, "api_keys", existing)


def get_settings() -> Settings:
    """Factory returning a fresh Settings instance (re-reads env)."""
    return Settings()
