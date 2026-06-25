"""FastAPI application factory.

``create_app`` accepts an optional ``session_factory`` so tests can inject a
testcontainers-backed factory. When omitted, builds one from settings.
"""

import os
from pathlib import Path

from fastapi import FastAPI

from kb_service.settings import Settings


def create_app(
    settings: Settings | None = None,
    session_factory=None,
) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title=settings.app_name)
    app.state.settings = settings

    if session_factory is None:
        from kb_service.db import create_engine, create_session_factory

        engine = create_engine(settings)
        session_factory = create_session_factory(engine)
    app.state.session_factory = session_factory

    # Storage: 默认本地 ./var/storage，可通过环境变量覆盖
    storage_root = Path(os.environ.get("STORAGE_ROOT", "./var/storage"))
    from kb_service.storage.local import LocalStorage
    app.state.storage = LocalStorage(root=storage_root)

    from kb_service.api import health as health_api
    from kb_service.api import kb as kb_api
    from kb_service.api import documents as documents_api
    from kb_service.api.errors import install_exception_handlers

    app.include_router(kb_api.router)
    app.include_router(documents_api.router)
    app.include_router(health_api.router)
    install_exception_handlers(app)
    return app


# Module-level instance for `uvicorn kb_service.main:app` invocation.
# Only built if env vars are present, so importing this module in tests
# (without DATABASE_URL set) does not crash.
if "DATABASE_URL" in os.environ and "VALKEY_URL" in os.environ:
    app = create_app()
