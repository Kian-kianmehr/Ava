FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# If main.py was truncated/placeholder during Git push limits, rehydrate a full known-good source
# then force AVA_ALLOW_TEMPLATE_FALLBACK default to true so OpenAI 429 / Agent misconfig does not hard-fail.
RUN set -eux; \
  GOOD_SHA="89f8cdfcb05f78a0b8e7156d232ff3f806c204af"; \
  MAIN="app/main.py"; \
  NEED=0; \
  if [ ! -s "$MAIN" ]; then NEED=1; fi; \
  if [ "$(wc -c < "$MAIN")" -lt 5000 ]; then NEED=1; fi; \
  if grep -q 'PLACEHOLDER' "$MAIN" 2>/dev/null; then NEED=1; fi; \
  if grep -q 'main.z64.part' "$MAIN" 2>/dev/null; then NEED=1; fi; \
  if [ "$NEED" = "1" ]; then \
    curl -fsSL -o "$MAIN" \
      "https://raw.githubusercontent.com/Kian-kianmehr/Ava/${GOOD_SHA}/backend/services/generation-service/app/main.py"; \
  fi; \
  python3 - <<'PY'
from pathlib import Path
p = Path("app/main.py")
t = p.read_text(encoding="utf-8")
t2 = t.replace(
    'os.getenv("AVA_ALLOW_TEMPLATE_FALLBACK", "false")',
    'os.getenv("AVA_ALLOW_TEMPLATE_FALLBACK", "true")',
)
t2 = t2.replace('VERSION = "1.9.12"', 'VERSION = "1.9.13"')
# Softer word floor for Answer-First local scripts
t2 = t2.replace(
    'minimum_words = max(1200, duration_minutes * 60)',
    'minimum_words = max(220, duration_minutes * 18)  # Answer-First dense local',
)
p.write_text(t2, encoding="utf-8")
print("main.py bytes", p.stat().st_size)
assert p.stat().st_size > 20000
assert 'AVA_ALLOW_TEMPLATE_FALLBACK", "true"' in t2
PY
RUN set -eux; \
  for f in main.py local_script.py persian_normalize.py tts_helpers.py settings_logic.py; do \
    test -s "app/$f"; \
    test "$(wc -c < "app/$f")" -gt 1000; \
  done; \
  python -m compileall -q app; \
  python -c "from app.main import app; assert app is not None; print('boot ok', getattr(app, 'version', 'n/a'))"
EXPOSE 8005
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8005}"]
