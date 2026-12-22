# AVA — Persian AI Podcast Maker

AVA generates topic-based Persian podcasts: configure format, duration, and voice, then listen and download real MP3 audio.

## Architecture

| Service | Role | Production URL |
|---------|------|----------------|
| Frontend (static) | Persian RTL UI | https://ava-podcast-maker.onrender.com/ |
| API Gateway | Auth + routing | https://ava-api-gateway-4vux.onrender.com/ |
| Auth | Guest + user JWT | https://ava-auth-service-4vux.onrender.com/ |
| Generation | Script + TTS jobs | https://ava-generation-service-4vux.onrender.com/ |
| Podcast | Library + social | Render service |
| Voices / Sources | Catalog helpers | Render services |

Generation pipeline: **Ava Agent / OpenAI → quality-checked Persian script → Edge TTS**. The local seeded fallback is intentionally short and topic-limited; it is not a substitute for a full 20–60 minute AI-generated episode.

## Core user flow

1. Enter a meaningful Persian topic  
2. Choose format (مستند / گفتگو / آموزشی / داستانی), duration (20–60 min), speakers, voice, tone  
3. Submit → real job ID, live status polling  
4. On completion: in-browser player + MP3 download  

## Local development

```bash
# Frontend
npm install && npm run dev

# Backend (from repo root)
docker compose -f backend/docker-compose.yml --env-file backend/.env.example up --build
```

Set `VITE_API_BASE_URL` to the gateway (local or production).

## Important environment variables

- `JWT_SECRET` — auth + ownership (required)  
- `OPENAI_API_KEY` / `AVA_AGENT_*` — required for full-length AI script generation; configure a non-empty key on both `ava-agent` and Generation, with active API quota.  
- `AVA_ALLOW_TEMPLATE_FALLBACK` — default `true`; permits a limited seeded local attempt, but does not bypass minimum-length or quality checks. Unknown topics fail instead of receiving generic filler.  
- `AUDIO_STORAGE_DIR` — local cache; durable audio is Supabase when `AVA_JOB_STORE_URL` is set  
- `JOB_TTL_SECONDS` — default 14400 (4h cleanup)  
- `CORS_ORIGINS` — frontend origins  

Gateway `GET /health` is liveness and always returns 200 when the process is up. Dependency status is `GET /ready` and may be 503 while free-tier services are cold. Do not point Render health checks at `/ready`.

Playback and download both use `GET /generation/jobs/{id}/audio` (add `download=1` to force attachment). The generation service fetches Storage itself and returns the MP3, so the browser is not redirected cross-origin. `?meta=1` still returns a signed URL for non-browser clients. Inline signed URLs require the updated `ava-job-store` function.

Secrets must never be committed. Configure them in the Render dashboard. If Agent reports `LLM provider is not configured`, set `OPENAI_API_KEY` on `ava-agent`. If Generation reports HTTP 429, check the Generation key's rate limit, quota, and billing status. Edge TTS only synthesizes audio; it cannot replace a failed script provider.

## API (via gateway)

- `POST /auth/guest` — guest token  
- `POST /generation/jobs` — start generation (Bearer)  
- `GET /generation/jobs/{id}` — status  
- `GET /generation/jobs/{id}/audio` — MP3 stream  

## Testing

```bash
npm test
pip install -r backend/requirements-test.txt && PYTHONPATH=. pytest backend/tests
```

## Known limitations

- Audio lives on ephemeral disk (`/tmp`); completed files are retained for `JOB_TTL_SECONDS` then cleaned.  
- Exact duration is approximate; measured length depends on TTS pacing.  
- ElevenLabs is optional; Edge TTS is the free Persian path.  
- Gateway may report `degraded` if optional catalog services are cold-starting on free tier.  

## License / product

Internal AVA production repository. Persian-first podcast generation MVP.
