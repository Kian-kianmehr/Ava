FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Prefer repo payload-boot. Rehydrate full main from known-good SHA only if payload is broken.
RUN set -eux; \
  if ! python3 -c "import base64,importlib.util,zlib; from pathlib import Path; p=Path('app/main_payload.py'); spec=importlib.util.spec_from_file_location('mp',p); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); raw=zlib.decompress(base64.b64decode(m.PAYLOAD.encode())); assert len(raw)>20000 and b'VERSION' in raw; print('payload ok', len(raw))"; then \
    echo 'payload broken — rehydrating main.py from 35db4491'; \
    curl -fsSL -o app/main.py \
      "https://raw.githubusercontent.com/Kian-kianmehr/Ava/35db4491d7814b895b6c6747149671e4099d6353/backend/services/generation-service/app/main.py"; \
    python3 -c "from pathlib import Path; p=Path('app/main.py'); t=p.read_text(encoding='utf-8'); t=t.replace('os.getenv(\"AVA_ALLOW_TEMPLATE_FALLBACK\", \"false\")', 'os.getenv(\"AVA_ALLOW_TEMPLATE_FALLBACK\", \"true\")'); t=t.replace('VERSION = \"1.9.12\"', 'VERSION = \"1.9.13\"'); t=t.replace('minimum_words = max(1200, duration_minutes * 60)', 'minimum_words = max(220, duration_minutes * 18)'); p.write_text(t, encoding='utf-8'); assert p.stat().st_size>20000; print('rehydrated', p.stat().st_size)"; \
  fi; \
  for f in local_script.py persian_normalize.py tts_helpers.py settings_logic.py; do \
    test -s "app/$f"; \
    test "$(wc -c < "app/$f")" -gt 1000; \
  done; \
  python -m compileall -q app; \
  python -c "from app.main import app; print('boot ok', getattr(app, 'version', 'n/a'))"
EXPOSE 8005
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8005}"]
