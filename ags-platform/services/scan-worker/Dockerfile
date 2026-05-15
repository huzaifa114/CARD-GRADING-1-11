# Stage 1: Build dependencies
FROM python:3.12-slim@sha256:401f6e1a67dad31a1bd78e9ad22d0ee0a3b52154e6bd30e90be696bb6a3d7461 AS builder

WORKDIR /build

# Install build dependencies
ENV PYTHONPATH=/install/lib/python3.12/site-packages
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    gcc \
    libc6-dev \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Copy local packages for installation
COPY packages /packages

# Install dependencies into a temporary directory
RUN pip install --no-cache-dir --prefix=/install \
    /packages/shared-schemas \
    /packages/observability \
    /packages/db-core \
    /packages/storage-client \
    /packages/queue-client \
    /packages/grading-engine

# Copy service code
COPY services/scan-worker /build/services/scan-worker
RUN pip install --no-cache-dir --upgrade --prefix=/install /build/services/scan-worker

# Stage 2: Final production image
FROM python:3.12-slim@sha256:401f6e1a67dad31a1bd78e9ad22d0ee0a3b52154e6bd30e90be696bb6a3d7461

# OpenCV runtime dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN groupadd -r ags && useradd -r -g ags -s /sbin/nologin ags

WORKDIR /app

# Copy installed packages and application code from builder
COPY --from=builder /install /usr/local
COPY --chown=ags:ags services/scan-worker/app /app/app

USER ags

# Healthcheck for worker via HTTP health server
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8080/health/live || exit 1

CMD ["celery", "-A", "app.celery_app", "worker", "-Q", "ags.scan", "-c", "2", "--loglevel=info"]
