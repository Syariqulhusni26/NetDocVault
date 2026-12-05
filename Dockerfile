# ==============================================================================
# NetDocVault Multi-Target Dockerfile (Web + AI Ingestion Worker)
# PT Belawan New Container Terminal (BNCT)
# ==============================================================================

FROM python:3.13.11-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Core system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libsqlite3-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# ------------------------------------------------------------------------------
# Target 1: Slim Web Application (Flask + Gunicorn)
# ------------------------------------------------------------------------------
FROM base AS web

COPY . /app
RUN mkdir -p /app/data /app/storage /app/storage/avatars /app/storage/rendered /app/logs

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:5000/health || exit 1

CMD ["gunicorn", "--workers", "2", "--threads", "4", "--timeout", "180", "--bind", "0.0.0.0:5000", "wsgi:app"]

# ------------------------------------------------------------------------------
# Target 2: AI Ingestion Worker (adds LibreOffice headless & Tesseract ind+eng)
# ------------------------------------------------------------------------------
FROM base AS worker

RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice-writer \
    libreoffice-calc \
    libreoffice-core \
    fonts-dejavu-core \
    fonts-liberation \
    tesseract-ocr \
    tesseract-ocr-ind \
    tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-ai-worker.txt /app/requirements-ai-worker.txt
RUN pip install --no-cache-dir -r /app/requirements-ai-worker.txt

COPY . /app
RUN mkdir -p /app/data /app/storage /app/storage/avatars /app/storage/rendered /app/logs

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import sqlite3, os; db=os.environ.get('NETDOCVAULT_DB_PATH','/app/data/netdocvault.db'); sqlite3.connect(db).execute('SELECT 1')" || exit 1

CMD ["python", "-m", "app.ai.ingestion.worker"]
