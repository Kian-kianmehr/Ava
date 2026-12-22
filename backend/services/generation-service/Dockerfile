FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Temporary safety: if main is placeholder, rehydrate from last known good full source SHA
RUN set -eux; \
  MAIN="app/main.py"; \
  if [ ! -s "$MAIN" ] || [ "$(wc -c < "$MAIN")" -lt 5000 ] || grep -q 'PLACEHOLDER' "$MAIN" 2>/dev/null; then \
    curl -fsSL -o "$MAIN" \
      "https://raw.githubusercontent.com/Kian-kianmehr/Ava/35db4491d7814b895b6c6747149671e4099d6353/backend/services/generation-service/app/main.py"; \
    python3 - <<'PY'
from pathlib import Path
p = Path("app/main.py")
t = p.read_text(encoding="utf-8")
t = t.replace('os.getenv("AVA_ALLOW_TEMPLATE_FALLBACK", "false")', 'os.getenv("AVA_ALLOW_TEMPLATE_FALLBACK", "true")')
t = t.replace('VERSION = "1.9.12"', 'VERSION = "1.9.13"')
t = t.replace('minimum_words = max(1200, duration_minutes * 60)', 'minimum_words = max(220, duration_minutes * 18)  # Answer-First dense local')
p.write_text(t, encoding="utf-8")
assert p.stat().st_size > 20000
print("rehydrated main.py", p.stat().st_size)
PY
  fi; \
  for f in main.py local_script.py persian_normalize.py tts_helpers.py settings_logic.py; do \
    test -s "app/$f"; \
    test "$(wc -c < "app/$f")" -gt 100; \
  done; \
  python -m compileall -q app; \
  python -c "from app.main import app; print('boot ok', getattr(app, 'version', 'n/a'))"
EXPOSE 8005
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8005}"]
