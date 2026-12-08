FROM python:3.12-slim

ARG FLOWCAST_GIT_SHA=
ENV FLOWCAST_GIT_SHA=$FLOWCAST_GIT_SHA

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
COPY scripts/install_model_bundle.py ./scripts/install_model_bundle.py

ARG FLOWCAST_MODEL_BUNDLE_URL=https://github.com/negiaryan19/flowcast/releases/download/models-v0.5.0/flowcast-models-v0.5.0.clean.tar.gz
ARG FLOWCAST_MODEL_BUNDLE_SHA256=0233075ad6ffd0e16d897400bb17caa85e9e9dc20ffe86972b3cdcb31cb37422
RUN python scripts/install_model_bundle.py \
      --url "${FLOWCAST_MODEL_BUNDLE_URL}" \
      --sha256 "${FLOWCAST_MODEL_BUNDLE_SHA256}" \
      --destination /app

RUN useradd --create-home --uid 10001 flowcast \
    && install -d -o flowcast -g flowcast /app/state
USER flowcast

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/health/ready', timeout=8)"

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
