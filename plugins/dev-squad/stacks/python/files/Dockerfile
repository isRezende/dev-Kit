# syntax=docker/dockerfile:1
# managed-by: dev-squad (bootstrap-stack). Multi-stage, imagem mínima, usuário não-root.
# Dependabot (ecossistema docker) atualiza as tags; fixe por digest se sua política exigir.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-install-project --no-dev
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev

FROM python:3.12-slim-bookworm
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --no-create-home app
COPY --from=build --chown=app:app /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app
USER 10001:10001
ARG APP_MODULE=app
ENV APP_MODULE=${APP_MODULE}
CMD ["sh", "-c", "exec python -m \"$APP_MODULE\""]
