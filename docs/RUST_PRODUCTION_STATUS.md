# AVA Rust Migration Status (2026-12-20)

Branch: `rust-migration/production-v1`

## Implemented
- Full Cargo workspace under `backend/rust/`
- Native SQLite job repository (claim/lease/complete/fail)
- Axum API matching frontend generation contracts
- OpenAI + xAI script providers + Answer-First local fallback
- TTS client to Python Edge TTS worker (documented boundary)
- Docker multi-stage build
- Unit tests for validation + job lifecycle

## Not yet production-cutover
- Render service for ava-api not deployed from this branch
- Auth + social podcast-service still Python
- Full E2E on Render with Rust API not verified here

## Why Python TTS remains
Edge TTS Persian neural voices have no production pure-Rust equivalent. Rust owns jobs/API/AI; Python owns Edge TTS synthesis via `/internal/generate`.
