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

Generation pipeline: **Ava Agent → OpenAI → structured local Persian fallback**. Audio: **Edge TTS** (Persian neural) with optional ElevenLabs when configured.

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
- `OPENAI_API_KEY` / `AVA_AGENT_*` — preferred script providers (optional)  
- `AVA_ALLOW_TEMPLATE_FALLBACK` — default `false`. Set `true` only to allow the short seeded local script. Unknown topics still fail instead of filler.  
- `AUDIO_STORAGE_DIR` — local cache; durable audio is Supabase when `AVA_JOB_STORE_URL` is set  
- `JOB_TTL_SECONDS` — default 14400 (4h cleanup)  
- `CORS_ORIGINS` — frontend origins  

Gateway `GET /health` is liveness and always returns 200 when the process is up. Dependency status is `GET /ready` and may be 503 while free-tier services are cold. Do not point Render health checks at `/ready`.

Playback and download both use `GET /generation/jobs/{id}/audio` (add `download=1` to force attachment). The generation service fetches Storage itself and returns the MP3, so the browser is not redirected cross-origin. `?meta=1` still returns a signed URL for non-browser clients. Inline signed URLs require the updated `ava-job-store` function.

Secrets must never be committed. Configure them in Render dashboard.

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
