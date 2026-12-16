# AVA Generation Core — Experimental Durable Path

**Branch:** `rust-migration/phase-1-persistence`  
**Status:** experimental / not production cutover

## What works in this branch

### Rust (`backend/services/generation-core`)
- `JobRepository` on PostgreSQL: create, claim (`SKIP LOCKED`), heartbeat, progress, sections, complete, fail/retry, cancel
- Binary `ava-generation-api` (Axum):
  - `POST /generation/jobs`
  - `GET /generation/jobs/{id}`
  - `POST /generation/jobs/{id}/cancel`
  - `GET /health`
- Worker loop claims jobs and calls Python `POST /internal/generate`
- Dockerfile multi-stage build for the binary
- CI workflow builds release binary + runs Postgres integration tests

### Python adapter
- `app/internal_adapter.py` exposes `POST /internal/generate`
- `app/main.py` bootstraps production generation logic and registers the adapter

## Required environment

Rust service:
- `DATABASE_URL` (Postgres)
- `PYTHON_GENERATION_URL` (generation-service base URL)
- `INTERNAL_SERVICE_TOKEN`
- `WORKER_CONCURRENCY` (default 2)
- `LISTEN_ADDR` (default `0.0.0.0:8080`)

Python generation-service:
- `INTERNAL_SERVICE_TOKEN` (same value)
- existing TTS/script keys unchanged

## Local smoke

```bash
# Postgres
export DATABASE_URL=postgres://ava:ava@localhost:5432/ava
export PYTHON_GENERATION_URL=http://127.0.0.1:8000
export INTERNAL_SERVICE_TOKEN=dev-token

cd backend/services/generation-core
cargo run --release --bin ava-generation-api
```

## What is NOT done (production blockers)

1. No Render service yet with `DATABASE_URL` wired
2. No durable object storage for MP3 (still local disk /tmp on free tier)
3. API gateway not switched to Rust for `/generation/*`
4. Frontend not pointed at experimental service
5. Full E2E (Persian job → restart worker → MP3 download) not verified in production
6. Do not merge to `master` until CI is green and the above are addressed

## Architecture (experimental)

```
Frontend → (optional) Gateway → ava-generation-api (Rust/Postgres)
                                      │
                                      ├─ claim / lease / progress
                                      └─ POST Python /internal/generate
                                              └─ script + Edge/ElevenLabs TTS
```
