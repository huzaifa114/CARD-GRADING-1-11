# Stage 1: Build dependencies
FROM python:3.12-slim@sha256:401f6e1a67dad31a1bd78e9ad22d0ee0a3b52154e6bd30e90be696bb6a3d7461 AS builder

WORKDIR /build

# Install build dependencies
ENV PYTHONPATH=/install/lib/python3.12/site-packages
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    gcc \
    libc6-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy local packages for installation
COPY packages /packages

# Install dependencies into a temporary directory
RUN pip install --no-cache-dir --upgrade --prefix=/install \
    /packages/shared-schemas \
    /packages/observability \
    /packages/db-core \
    /packages/storage-client \
    /packages/queue-client \
    /packages/grading-engine

# Copy service code
COPY services/core-api /build/services/core-api
RUN pip install --no-cache-dir --upgrade --prefix=/install /build/services/core-api

# Stage 2: Final production image
FROM python:3.12-slim@sha256:401f6e1a67dad31a1bd78e9ad22d0ee0a3b52154e6bd30e90be696bb6a3d7461

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN groupadd -r ags && useradd -r -g ags -s /sbin/nologin ags

WORKDIR /app

# Copy installed packages and application code from builder
COPY --from=builder /install /usr/local
COPY --chown=ags:ags services/core-api/app /app/app

# Ensure logs directory exists and is writable
RUN mkdir -p /app/logs && chown ags:ags /app/logs

USER ags
EXPOSE 8002

# Healthchecks: Live and Ready
HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD curl -f http://localhost:8002/health/live || exit 1

# Graceful shutdown: Uvicorn handles SIGTERM by default
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002", "--workers", "2", "--no-access-log"]
