# Prudex API. Build from backend/:  docker build -t prudex-api .
# Layers go from least to most often changed, so a code edit reuses the
# dependency and vector-index layers instead of re-embedding the corpus.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN useradd --create-home --uid 10001 prudex
WORKDIR /app

# 1. Dependencies: rebuilt only when requirements.txt changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

# 2. Vector indexes: rebuilt only when the knowledge base or the engines that embed it change.
COPY knowledge_base/ ./knowledge_base/
COPY engines/ ./engines/
COPY scripts/build_index.py ./scripts/build_index.py
RUN python scripts/build_index.py

# 3. Application code.
COPY . .
RUN mkdir -p data && chown -R prudex:prudex /app
USER prudex

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"
# Exec form, so uvicorn gets SIGTERM directly and shuts down gracefully.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
