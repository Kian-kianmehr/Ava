FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Production builds use only the source tracked in this repository.
# No historical commit downloads and no runtime source rewriting.
RUN set -eux; \
  for f in main.py local_script.py persian_normalize.py tts_helpers.py settings_logic.py; do \
    test -s "app/$f"; \
    test "$(wc -c < "app/$f")" -gt 1000; \
  done; \
  python -m compileall -q app; \
  python -c "from app.main import app; print('boot ok', getattr(app, 'version', 'n/a'))"
EXPOSE 8005
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8005}"]
