# AVA Generation Core (Rust)

This crate is the first isolated Rust migration boundary. It implements the durable PostgreSQL job repository: idempotent creation, atomic worker leases with `SKIP LOCKED`, heartbeats, monotonic progress, section checkpoints, retries, cancellation, and completion guarded by a persisted audio object key.

## Current integration status

This branch is deliberately **not wired to the production gateway or Render service yet**. The existing Python API remains the production route until the Rust API adapter, Python TTS adapter, storage upload, and restart E2E contract tests are complete. Do not deploy this crate as the generation endpoint yet.

## Configuration

- `DATABASE_URL`: PostgreSQL connection string.
- The service role must be server-side only. Never expose database or Supabase secret keys to the browser.

## Verification

```sh
cargo fmt --check
cargo test
```

The migration is embedded via SQLx and creates only the job tables. The Supabase-specific bucket provisioning remains in `backend/migrations/20261216_durable_generation_jobs.sql`.
