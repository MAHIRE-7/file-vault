# Python runtime
FROM python:3.12-slim

# Prevent Python from writing .pyc files and buffer logs for Docker output
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_HOST=0.0.0.0 \
    APP_PORT=8000

WORKDIR /app

# Install Python dependencies first for better layer caching
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# Create a non-root user to run the application
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser

# Copy application source and static assets (never copy .env)
COPY --chown=appuser:appgroup app ./app
COPY --chown=appuser:appgroup static ./static

USER appuser

EXPOSE 8000

# Verify app, AWS RDS PostgreSQL, and Amazon S3 connectivity
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.getenv('APP_PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health', timeout=5)" || exit 1

# Run FastAPI via Uvicorn while respecting APP_HOST and APP_PORT from .env
CMD ["sh", "-c", "exec uvicorn app.main:app --host ${APP_HOST:-0.0.0.0} --port ${APP_PORT:-8000}"]
