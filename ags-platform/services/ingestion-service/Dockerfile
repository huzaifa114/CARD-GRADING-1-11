FROM python:3.12-slim@sha256:401f6e1a67dad31a1bd78e9ad22d0ee0a3b52154e6bd30e90be696bb6a3d7461

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd -r ags && useradd -r -g ags -s /sbin/nologin ags

WORKDIR /packages
COPY packages/shared-schemas /packages/shared-schemas
COPY packages/observability   /packages/observability
COPY packages/db-core         /packages/db-core
COPY packages/storage-client  /packages/storage-client
COPY packages/queue-client    /packages/queue-client

RUN pip install --no-cache-dir --upgrade \
    /packages/shared-schemas \
    /packages/observability \
    /packages/db-core \
    /packages/storage-client \
    /packages/queue-client

WORKDIR /app
COPY --chown=ags:ags services/ingestion-service /app
RUN pip install --no-cache-dir --upgrade uvicorn fastapi email-validator .

USER ags

CMD ["python", "-m", "app.watcher"]
