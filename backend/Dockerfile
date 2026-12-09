FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install --no-install-recommends -y nodejs npm \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend/app /app/backend/app
COPY backend/samples /app/backend/samples
COPY backend/codereview /app/backend/codereview
COPY backend/tools/eslint/package.json backend/tools/eslint/package-lock.json /app/backend/tools/eslint/
COPY backend/tools/eslint/eslint.config.mjs /app/backend/tools/eslint/
RUN npm ci --omit=dev --prefix /app/backend/tools/eslint

WORKDIR /app/backend
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
