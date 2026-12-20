FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Restore full main.py from last known-good commit if boot/placeholder is present, then apply MVP patches.
RUN set -eux; \
  MAIN=app/main.py; \
  BYTES=$(wc -c < "$MAIN" || echo 0); \
  if [ "$BYTES" -lt 15000 ]; then \
    curl -fsSL "https://raw.githubusercontent.com/Kian-kianmehr/Ava/5684479a4b216aa5007bf9cf68eefee2b193d25e/backend/services/generation-service/app/main.py" -o "$MAIN"; \
  fi; \
  python -c "from pathlib import Path; import re; p=Path('app/main.py'); t=p.read_text(encoding='utf-8'); t=t.replace('os.getenv(\"AVA_ALLOW_TEMPLATE_FALLBACK\", \"false\")', 'os.getenv(\"AVA_ALLOW_TEMPLATE_FALLBACK\", \"true\")'); t=re.sub(r'minimum_words\\s*=\\s*max\\([^)]+\\)', 'minimum_words = max(220, duration_minutes * 18)', t, count=1); p.write_text(t, encoding='utf-8'); print('main bytes', p.stat().st_size); assert p.stat().st_size > 15000"
RUN set -eux; \
  for f in main.py local_script.py persian_normalize.py tts_helpers.py settings_logic.py; do \
    test -s "app/$f"; \
    test "$(wc -c < "app/$f")" -gt 1000; \
  done; \
  python -m compileall -q app; \
  python -c "from app.main import app; assert app is not None; from app.local_script import local_persian_script; s=local_persian_script({'topic': 'تاریخچه قهوه', 'duration_minutes': 20}); assert len(s.split()) > 100"
EXPOSE 8005
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8005}"]
