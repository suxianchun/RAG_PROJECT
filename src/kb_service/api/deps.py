"""FastAPI dependencies.

``get_session`` reads ``request.app.state.session_factory`` which is set in
``main.create_app``. This keeps the dependency signature simple and avoids
parameter-style injection that FastAPI cannot resolve.
"""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    async with factory() as s:
        yield s
