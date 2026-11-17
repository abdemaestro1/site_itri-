# syntax=docker/dockerfile:1
# =============================================================================
# DataPrep Studio — backend (FastAPI + pandas + scikit-learn)
#
# Multi-stage build:
#   stage 1 (builder)  — install the production dependencies into a venv
#   stage 2 (runtime)  — slim image with only the venv + application code
#
# Result: no compilers, no pip cache, no tests, non-root user.
# =============================================================================


# --------------------------------------------------------------------------- #
# Stage 1 — build the virtualenv
# --------------------------------------------------------------------------- #
FROM python:3.12-slim AS builder

# Reproducible, quiet builds
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# Packages needed only while installing dependencies:
#   build-essential — fallback if a dependency ships no prebuilt wheel
#   libgomp1        — OpenMP runtime used by numpy / scipy / scikit-learn
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# requirements.txt contains production dependencies only (no dev/test extras),
# so this step installs exactly what the running service needs.
COPY requirements.txt ./
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt


# --------------------------------------------------------------------------- #
# Stage 2 — runtime image
# --------------------------------------------------------------------------- #
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_ENV=production \
    PORT=8000 \
    LOG_LEVEL=info \
    SERVE_FRONTEND=false

# Runtime shared libraries for the scientific stack (OpenMP) + CA certificates.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Virtualenv produced by the builder stage (uvicorn, pandas, scikit-learn, …)
COPY --from=builder /opt/venv /opt/venv

WORKDIR /app

# Application code only — tests, caches and .env never enter the image.
COPY app ./app

# Least privilege: run as an unprivileged, non-login system user.
RUN useradd --system --create-home --uid 10001 --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app
USER appuser

# Default port (the actual port is read from $PORT at runtime).
EXPOSE 8000

# Liveness probe against the dedicated /health endpoint.
# Uses the standard library only, so no curl/wget is needed in the image.
HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/health', timeout=3)"

# PORT and LOG_LEVEL are supplied by the environment (.env / docker-compose.yml).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --log-level \"${LOG_LEVEL:-info}\""]
