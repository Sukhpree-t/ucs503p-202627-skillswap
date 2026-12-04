FROM python:3.12-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY skillswap_backend.py .
COPY skillswap_ledger.py .
COPY skillswap_rpc.py .
COPY skillswap_daily.py .
COPY skillswap_google.py .

# Environment defaults
ENV PORT=8000
ENV HOST=0.0.0.0

EXPOSE 8000

CMD ["sh", "-c", "uvicorn skillswap_backend:app --host 0.0.0.0 --port ${PORT}"]
