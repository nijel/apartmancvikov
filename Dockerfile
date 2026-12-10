FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv
FROM python:3.15-slim-bookworm@sha256:703fe652e2a2e47adbeaad9e7513221004a80f013c7c2e01a5ddccf2854c43cc AS base

FROM base AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    PATH=/opt/venv/bin:$PATH \
    DJANGO_SETTINGS_MODULE=apartmancvikov.container_settings \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends gettext tzdata \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-default-groups
COPY LICENSE manage.py ./
COPY apartmancvikov/ apartmancvikov/
RUN DJANGO_SECRET_KEY=asset-build-only python manage.py compilemessages \
    && DJANGO_SECRET_KEY=asset-build-only python manage.py collectstatic --noinput

FROM base
LABEL org.opencontainers.image.source="https://github.com/nijel/apartmancvikov"
ENV PATH=/opt/venv/bin:$PATH \
    DJANGO_SETTINGS_MODULE=apartmancvikov.container_settings \
    GRANIAN_BLOCKING_THREADS=4 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 django \
    && useradd --system --uid 10001 --gid django --no-create-home django \
    && install -d -o django -g django /data
COPY --from=build /opt/venv/ /opt/venv/
COPY --from=build /app/ /app/
USER django
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=3 \
    CMD test "$(curl --noproxy '*' --fail --silent --show-error --max-time 3 --write-out '%{http_code}' http://127.0.0.1:8000/healthz)" = "$(printf 'ok\n200')"
CMD ["granian", "--interface", "wsgi", "--host", "0.0.0.0", "--port", "8000", "--no-ws", "--access-log", "--static-path-expires", "2592000", "--static-path-route", "/static", "--static-path-mount", "/app/staticfiles", "apartmancvikov.wsgi:application"]
