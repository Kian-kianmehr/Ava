FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN set -eux; \
  test -s app/main.py; \
  test -s app/main_payload.py; \
  test "$(wc -c < app/main_payload.py)" -gt 10000; \
  for f in local_script.py persian_normalize.py tts_helpers.py settings_logic.py; do \
    test -s "app/$f"; \
    test "$(wc -c < "app/$f")" -gt 1000; \
  done; \
  python -m compileall -q app; \
  python -c "from app.main import app; print('boot ok', getattr(app, 'version', 'n/a'))"
EXPOSE 8005
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8005}"]
