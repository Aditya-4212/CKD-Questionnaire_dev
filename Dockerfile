# syntax=docker/dockerfile:1
# Production image: the React frontend is built in a Node stage, then served by FastAPI (Uvicorn) in a small
# Python image that runs as a non-root user. The database is PostgreSQL + PostGIS (see docker-compose.yml).

# ---- 1. frontend (TypeScript type check + Vite build)
FROM node:22-alpine AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. backend
FROM python:3.12-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CKD_DATA_DIR=/data
WORKDIR /app
# Tesseract OCR reads scanned PDF pages: English and the seven Indian languages of the questionnaires.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-tel \
        tesseract-ocr-hin tesseract-ocr-kan tesseract-ocr-ori tesseract-ocr-tam tesseract-ocr-ben tesseract-ocr-nep \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 ckd && mkdir -p /data && chown ckd:ckd /data
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY backend/ backend/
COPY run.py ./
COPY --from=frontend /src/frontend/dist frontend/dist
USER ckd
WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/auth/status', timeout=4)" || exit 1
# Migrations run at startup (app/database.py). Forwarded client addresses are NOT trusted from just anyone
# (no --forwarded-allow-ips "*"): a forged X-Forwarded-For must never look like a request from the server itself.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
