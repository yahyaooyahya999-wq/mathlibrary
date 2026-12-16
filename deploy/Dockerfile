# Public MathLibrary - production image
FROM python:3.13-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# LibreOffice renders DOCX -> PDF with full fidelity (colors, boxes, symbols).
# Fonts cover Arabic + Latin lessons.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libreoffice-writer-nogui \
        fonts-dejavu-core \
        fonts-noto-core \
        fonts-noto-extra \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY shared ./shared
COPY cloud ./cloud
COPY static ./static

# Writable data directory for SQLite fallback + local PDF storage.
RUN mkdir -p /data/pdfs \
    && useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app /data

USER appuser

ENV STORAGE_DIR=/data/pdfs \
    DATABASE_URL=sqlite:////data/cloud.db \
    ENV=production \
    BEHIND_PROXY=1 \
    PORT=8000

EXPOSE 8000

# Bind $PORT when the platform provides one (Render, Railway, Fly.io...);
# fall back to 8000 for local Docker Compose runs.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD sh -c "python -c \"import os,urllib.request,sys; p=os.environ.get('PORT','8000'); sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{p}/api/health', timeout=4).status == 200 else 1)\""

CMD ["sh", "-c", "exec gunicorn --workers ${WEB_CONCURRENCY:-3} --threads 4 --worker-class gthread --timeout 120 --graceful-timeout 30 --access-logfile - --bind 0.0.0.0:${PORT:-8000} cloud.wsgi:app"]
