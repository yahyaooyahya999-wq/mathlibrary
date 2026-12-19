# EduNex - image legere pour Oracle Cloud Always Free (ARM64 / amd64).
# Pas de LibreOffice : le convertisseur de secours integrate suffit et garde
# l'image petite, ce qui accelere le premier deploiement.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY shared ./shared
COPY cloud ./cloud
COPY static ./static

RUN mkdir -p /data/pdfs \
 && useradd --create-home --uid 10001 appuser \
 && chown -R appuser:appuser /app /data

USER appuser

ENV STORAGE_DIR=/data/pdfs \
    STORAGE_BACKEND=local \
    PORT=8000

EXPOSE 8000

CMD ["sh", "-c", "exec gunicorn --workers ${WEB_CONCURRENCY:-2} --threads 4 --worker-class gthread --timeout 120 --graceful-timeout 30 --access-logfile - --bind 0.0.0.0:8000 cloud.wsgi:app"]
