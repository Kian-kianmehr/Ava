# AVA production / Rust status (2026-12-22)

## Production (Render)
- Generation: Python FastAPI, Dockerfile rehydrates full main.py from commit 35db4491 if repo main is placeholder/truncated (git push payload limits)
- Defaults after rehydrate: VERSION 1.9.13, AVA_ALLOW_TEMPLATE_FALLBACK=true, word floor max(220, d*18)
- TTS: Edge TTS fa-IR neural
- E2E 2026-12-22: job 77169afc completed; audio_url returned

## Rust
- Workspace at backend/rust/ (not production cutover)
- Remaining Python runtime: generation-service, auth, podcast, gateway, voices, sources, ava-agent

## Known git constraint
Large main.py (~48KB) cannot always be pushed in one GitHub API Contents call from this agent; Dockerfile safety net preserves production builds.
