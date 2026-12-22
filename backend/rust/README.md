# AVA Rust Backend (v2 workspace)

Rust job API + orchestration for generation.

**Production generation on Render currently still runs the Python generation-service.**
Edge TTS Persian neural has no production pure-Rust equivalent.

## Status
Landed on master for review and CI. Not the live Render generation runtime yet.

## Build (Rust 1.85+)
```bash
cargo check --workspace
cargo test -p ava-common -p ava-core
cargo build --release -p ava-api -p ava-worker
```
