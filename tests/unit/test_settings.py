import os

import pytest
from pydantic import ValidationError

from kb_service.settings import Settings


def test_settings_loads_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@host:5432/db")
    monkeypatch.setenv("VALKEY_URL", "valkey://localhost:6379/0")
    monkeypatch.setenv("API_KEY_DEEPSEEK", "sk-fake")

    s = Settings()

    assert s.database_url == "postgresql+asyncpg://u:p@host:5432/db"
    assert s.valkey_url == "valkey://localhost:6379/0"
    assert s.api_keys.get("deepseek") == "sk-fake"
    assert s.app_name == "kb-service"  # 默认值


def test_settings_missing_required_raises(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VALKEY_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings()
