# SuperMart AI Ops Agent Dockerfile
FROM python:3.11-slim

# Prevent Python from writing .pyc and enable unbuffered output
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Install system dependencies for ReportLab, Barcode rendering, PostgreSQL, and Audio decoding
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    libzbar0 \
    libsndfile1 \
    ffmpeg \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first for efficient Docker layer caching
COPY requirements.txt /app/
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY . /app/

# Expose internal HTTP server port
EXPOSE 8080

# Health check against built-in HTTP server
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8080/health || exit 1

# Default command to start the Telegram bot
CMD ["python", "bot.py"]

