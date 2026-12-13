# Public MathLibrary - production image
FROM python:3.13-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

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

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

CMD ["sh", "-c", "exec gunicorn --workers ${WEB_CONCURRENCY:-3} --threads 4 --worker-class gthread --timeout 120 --graceful-timeout 30 --access-logfile - --bind 0.0.0.0:8000 cloud.wsgi:app"]
