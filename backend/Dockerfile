# S5 Backend Dockerfile (Python 3.12+ / FastAPI / SQLAlchemy / Alembic)
# Note: Requires backend/pyproject.toml (scaffolded in Phase 1, task P1-001).

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System dependencies required for PostgreSQL client builds and PyMuPDF
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies when pyproject.toml is present
COPY pyproject.toml* README.md* ./
RUN if [ -f pyproject.toml ]; then pip install --upgrade pip && pip install -e ".[dev]"; fi

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
