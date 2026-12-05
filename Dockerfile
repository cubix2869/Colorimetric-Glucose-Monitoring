# Research API for hosting (Render). Uses the committed portable model exports in
# apps/web/public/generated; the private models/ and data/ directories are never copied.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 BST_PUBLIC_MODE=1
WORKDIR /app
COPY pyproject.toml ./
COPY backend ./backend
COPY vision ./vision
COPY ml ./ml
COPY hardware ./hardware
COPY scripts ./scripts
COPY apps/web/public/generated ./apps/web/public/generated
COPY docs/research/literature.json ./docs/research/literature.json
RUN pip install -e . && useradd --create-home app && chown -R app /app
USER app
EXPOSE 8000
CMD ["sh", "-c", "uvicorn backend.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=*"]
