# AVA Generation Core — Experimental Durable Path

## What this is
Rust owns durable job state in PostgreSQL (leases, retries, events).
Python generation-service still runs Persian script + Edge/ElevenLabs TTS via `POST /internal/generate`.

## Required env
- `DATABASE_URL` — Postgres connection string
- `PYTHON_GENERATION_URL` — base URL of generation-service (e.g. http://generation:8000)
- `INTERNAL_SERVICE_TOKEN` — shared secret; must match generation-service
- `WORKER_CONCURRENCY` — default 2
- `LISTEN_ADDR` — default 0.0.0.0:8080

## Generation-service env
- `INTERNAL_SERVICE_TOKEN` — same secret
- existing TTS/script keys unchanged

## Local smoke
```bash
export DATABASE_URL=postgres://ava:ava@localhost:5432/ava
export PYTHON_GENERATION_URL=http://127.0.0.1:8000
export INTERNAL_SERVICE_TOKEN=dev-token
cargo run --release --bin ava-generation-api
```

## API
- `POST /generation/jobs` + Bearer
- `GET /generation/jobs/{id}`
- `POST /generation/jobs/{id}/cancel`
- `GET /health`

Production cutover still requires Render DATABASE_URL, durable audio bucket, and gateway routing switch.
