# Folio in one container: FastAPI serves the API (/v1) and the built React app (everything else).
#
#   stage "web"  (node)    frontend/ ──npm run build──▶ backend/static/
#   final stage  (python)  uv installs backend deps, copies app + static, migrates, runs uvicorn
#
# Build:  docker build -t folio .
# Run:    docker run -p 8040:8040 -e DATABASE_URL=postgresql+psycopg://... -v folio-data:/data folio
# Modal does not use this file (see modal_app.py); it is for any container host and for CI.

FROM node:22-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" \
    STORAGE_DIR=/data/files MODEL_CACHE_DIR=/data/models ENV=prod
# No apt packages needed: rapidocr/onnxruntime/opencv-headless and pypdfium2/Pillow wheels bundle their libraries.
RUN pip install --no-cache-dir uv==0.12.22
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
COPY --from=web /src/backend/static ./static
RUN useradd --create-home appuser && mkdir -p /data && chown -R appuser /app /data
USER appuser
EXPOSE 8040
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8040}"]
