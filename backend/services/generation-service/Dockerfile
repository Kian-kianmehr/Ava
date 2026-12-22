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
  for f in main_pa_0.py main_pa_1.py main_pa_2.py main_pb_0.py main_pb_1.py main_pb_2.py; do \
    test -s "app/$f"; \
  done; \
  for f in local_script.py persian_normalize.py tts_helpers.py settings_logic.py; do \
    test -s "app/$f"; \
    test "$(wc -c < "app/$f")" -gt 1000; \
  done; \
  python -m compileall -q app; \
  python -c "from app.main import app; print('boot ok', getattr(app, 'version', 'n/a'))"
EXPOSE 8005
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8005}"]
