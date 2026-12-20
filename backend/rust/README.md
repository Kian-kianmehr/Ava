# AVA Rust Backend v2

Rust-first job API + orchestration. Edge TTS remains Python (no production pure-Rust fa-IR neural TTS).

## Build
```bash
cargo check --workspace
cargo test -p ava-common -p ava-core
cargo run -p ava-api
```

## Env
- LISTEN_ADDR, GENERATION_DB_PATH, AUDIO_STORAGE_DIR, JWT_SECRET
- PYTHON_GENERATION_URL, INTERNAL_SERVICE_TOKEN
- OPENAI_API_KEY / XAI_API_KEY (optional)
- AVA_ALLOW_TEMPLATE_FALLBACK (default true)
