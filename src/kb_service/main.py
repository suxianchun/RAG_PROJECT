"""FastAPI application factory.

``create_app`` accepts an optional ``session_factory`` so tests can inject a
testcontainers-backed factory. When omitted, builds one from settings.
"""

from fastapi import FastAPI

from kb_service.settings import Settings


def create_app(
    settings: Settings | None = None,
    session_factory=None,
) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title=settings.app_name)
    app.state.settings = settings

    # session factory stored on app.state; api.deps.get_session reads it from there
    if session_factory is None:
        from kb_service.db import create_engine, create_session_factory
        engine = create_engine(settings)
        session_factory = create_session_factory(engine)
    app.state.session_factory = session_factory

    return app
