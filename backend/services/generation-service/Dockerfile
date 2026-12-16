FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Rehydrate critical sources from last known-good commit if placeholders slipped in
RUN set -e; \
  GOOD=06201fa24d54fe311eff183180063ebdc67e2d22; \
  BASE="https://raw.githubusercontent.com/Kian-kianmehr/Ava/${GOOD}/backend/services/generation-service/app"; \
  for f in main.py persian_normalize.py local_script.py tts_helpers.py settings_logic.py; do \
    if [ ! -s "app/$f" ] || grep -q '^PLACEHOLDER$' "app/$f" 2>/dev/null || [ "$(wc -c < app/$f)" -lt 2000 ]; then \
      echo "Rehydrating app/$f from $GOOD"; \
      curl -fsSL "$BASE/$f" -o "app/$f"; \
    fi; \
  done; \
  python -m compileall -q app
EXPOSE 8005
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8005}"]
