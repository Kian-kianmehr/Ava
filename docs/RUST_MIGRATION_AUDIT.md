# AVA Rust Migration — Repository Audit (2026-12-16)

## Audited revision

- Branch: master
- HEAD: e7db347e66f20e9c1709d49ccffb8112a0ec8515
- Frontend: React 18, TypeScript 5, Vite 6, Vitest
- Backend: FastAPI/Python services behind an Axum-replacement candidate boundary (current gateway is Python/httpx)
- Deployment: Render, Frankfurt, services on the free plan except ava-agent.

## Service map

| Service | Runtime | Persistence currently declared | Role |
|---|---|---|---|
| ava-podcast-maker | Static React build | Browser localStorage for token | UI/player/auth |
| api-gateway | Python FastAPI/httpx | none | reverse proxy |
| auth-service | Python FastAPI | SQLite `/data/auth.sqlite3` | registration, login, guest auth, JWT |
| podcast-service | Python FastAPI | SQLite `/data/podcasts.sqlite3` | library and social features |
| sources-service | Python FastAPI | SQLite `/data/sources.sqlite3` | source records |
| voices-service | Python FastAPI | none | voice catalogue |
| generation-service | Python FastAPI | SQLite `/tmp/ava-jobs.sqlite3`, audio `/tmp/ava-audio` | script + Edge TTS/ElevenLabs + job status |
| ava-agent | Python service | SQLite `/app/data/ava-agent.sqlite3` + Render disk | research/script agent |

## Verified production risks

1. Generation service is a single free Render instance and has no persistent disk. Render config sets `GENERATION_DB_PATH=/tmp/ava-jobs.sqlite3` and `AUDIO_STORAGE_DIR=/tmp/ava-audio`.
2. Generation service code uses SQLite and process-local `asyncio.create_task`; restart can lose both the in-flight task and all job/audio state. Startup requeues rows only if the SQLite file itself survived, which it does not on ephemeral storage.
3. The generation service environment variable list does not contain `DATABASE_URL`, `SUPABASE_URL`, or a server-side Storage credential.
4. The Supabase project `Ava Podcast Studio` (ref `egxpffyalyjcvufadttm`) is active and has `ava_generation_jobs` and `ava_podcasts` tables, but both are empty. The generation service does not use those tables. The existing schema has a required UUID user FK, which does not yet map cleanly to guest identities from the separate Auth SQLite database.
5. Supabase Storage has no bucket configured for AVA audio.
6. Supabase migration history reports only `ava_mvp_core_schema`; the social-layer SQL file exists in Git but is not recorded in migration history. Treat migration drift as an item to reconcile before production DDL.
7. Render service inventory contains the six AVA services plus ava-agent. The gateway and all services are currently configured to auto-deploy from master. Rust must be introduced behind a separate service/branch until E2E acceptance passes.
8. Current frontend API contract uses `POST /generation/jobs`, `GET /generation/jobs/{id}`, `GET /generation/jobs/{id}/audio`, and `POST /generation/jobs/{id}/cancel`. The client status timeout is 30 seconds and job creation currently has no idempotency header.
9. Current generation source still contains Python orchestration, sequential chunk synthesis, SQLite progress updates, and local-file MP3 concatenation. Edge TTS should remain the TTS provider while the durable orchestration is migrated.
10. Current readiness reports local-template fallback as degraded; that path must not be represented as equivalent to research-grounded generation.

## Migration boundary

- Keep React/TypeScript and preserve Persian RTL/auth.
- Retain Python for Persian script quality/normalization and Edge TTS until the stateless adapter is tested.
- Rust owns durable job state, idempotency, leases, retries, section checkpoints, bounded worker scheduling, event history, and audio metadata validation.
- PostgreSQL is the source of truth; private Supabase Storage is the audio object store.
- Keep old Python routes in place until contract tests against Rust pass and a controlled cutover is possible.

## Baseline status

No production performance numbers were inferred from source code. The existing repository does not include a reproducible load/latency benchmark suite. Baseline measurement is pending instrumented runs against a stable environment. The first measurements should isolate API create/status latency from TTS provider wall time.

## Acceptance gates still open

- Rust HTTP adapter and Python TTS adapter contract.
- Render environment configuration for DATABASE_URL and server-side Supabase Storage credentials.
- Private audio bucket provisioning and signed download flow.
- Guest identity mapping and cross-service ownership verification.
- End-to-end section resume after restart.
- Real Persian MP3 validation after restart.
- Benchmarks and production deployment.
