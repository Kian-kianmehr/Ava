FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Fail the image build if a required module is missing, truncated, or syntactically invalid.
RUN set -eux; \
  for f in main.py local_script.py persian_normalize.py tts_helpers.py settings_logic.py; do \
    test -s "app/$f"; \
    test "$(wc -c < "app/$f")" -gt 1000; \
  done; \
  python -m compileall -q app; \
  python -c "from app.main import app; assert app is not None"
EXPOSE 8005
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port \${PORT:-8005}"]
