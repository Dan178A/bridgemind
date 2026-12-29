# BridgeMind API — imagen para la demo local (`docker compose up`) y despliegue.
FROM ghcr.io/astral-sh/uv:0.11.21 AS uv

FROM python:3.15-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY --from=uv /uv /uvx /bin/
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY *.py ./

EXPOSE 8185

CMD [".venv/bin/uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8185"]
