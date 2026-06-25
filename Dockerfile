# syntax=docker/dockerfile:1.7
FROM python:3.13-slim

WORKDIR /app

# asyncpg requires libpq-dev + gcc only at build time
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY src ./src
COPY alembic ./alembic
COPY alembic.ini ./
COPY config ./config

RUN pip install --no-cache-dir -e ".[dev]"

EXPOSE 8000
CMD ["uvicorn", "kb_service.main:app", "--host", "0.0.0.0", "--port", "8000"]
