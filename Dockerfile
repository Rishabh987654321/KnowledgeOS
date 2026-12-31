# The API, for hosting. With EMBEDDED_WORKER=true it also reads the documents.
FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /bin/uv
WORKDIR /srv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/
COPY apps/worker/pyproject.toml apps/worker/
COPY packages/common/pyproject.toml packages/common/
COPY packages/db/pyproject.toml packages/db/
COPY packages/rag/pyproject.toml packages/rag/
RUN uv sync --locked --no-dev --no-install-workspace
COPY scripts/setup_tokenizer.py scripts/
RUN python scripts/setup_tokenizer.py
COPY packages packages
COPY apps/api/app apps/api/app
COPY apps/worker/worker apps/worker/worker
RUN uv sync --locked --no-dev

FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
RUN useradd --system --uid 10001 --no-create-home app
WORKDIR /srv
COPY --from=build /srv /srv
# Two memory pools instead of one per thread: a small server has little to spare.
ENV PATH=/srv/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MALLOC_ARENA_MAX=2
USER app
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-10000} --no-server-header --no-access-log --timeout-graceful-shutdown 20"]
