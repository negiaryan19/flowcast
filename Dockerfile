FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLOWCAST_DISABLE_DOTENV=true \
    FLOWCAST_MODEL_PATH=/app/artifacts/traffic_volume_1h.joblib \
    FLOWCAST_AUTH_DB=/app/state/accounts.sqlite3 \
    PORT=8000

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY api ./api
COPY config ./config
COPY db ./db
COPY ml ./ml

RUN python -m ml.train && rm -rf /app/data /app/reports

RUN useradd --create-home --uid 10001 flowcast \
    && install -d -o flowcast -g flowcast /app/state
USER flowcast

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/health/ready', timeout=8)"

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
