# =============================================================================
# Dockerfile - Masarak (مسارك) AI Engine Container
# =============================================================================

FROM python:3.11-slim

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0

WORKDIR /app

# Install minimal OS dependencies for PDF processing & SQLite
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency specifications
COPY requirements.txt .

# Install Python packages
RUN pip install --upgrade pip && \
    pip install -r requirements.txt

# Copy application codebase and dataset
COPY . .

# Hydrate SQLite DB if absent, build embeddings if missing, and pre-cache FastEmbed ONNX weights
RUN python scripts/migrate_to_db.py || true && \
    python -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/all-MiniLM-L6-v2')" && \
    if [ ! -f data/processed/job_embeddings.npz ]; then python scripts/build_embeddings.py || true; fi

# Expose Streamlit & FastAPI ports
EXPOSE 8501 8000

# Health check
HEALTHCHECK CMD curl --fail http://localhost:8000/health || exit 1

# Default to FastAPI Microservice (override command for Streamlit dashboard in docker-compose)
CMD ["uvicorn", "src.api_server:app", "--host", "0.0.0.0", "--port", "8000"]
