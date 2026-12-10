# Ava backend
FastAPI microservices: Gateway, Auth, Podcasts, Sources, Voices, Generation. The browser only calls Gateway.

## Run locally
`cp backend/.env.example backend/.env`
`docker compose --env-file backend/.env -f backend/docker-compose.yml up --build`
Gateway docs: http://localhost:8000/docs

## API
- `/auth/register`, `/auth/login`, `/auth/me`
- `/podcasts/projects` CRUD
- `/sources/sources` CRUD/list
- `/voices/catalog`, `/voices/providers`
- `/generation/jobs`, `/generation/jobs/{id}`, `/generation/jobs/{id}/cancel`, `/generation/jobs/{id}/audio`

## Real generation
Generation creates a persisted job, calls OpenAI Chat Completions to produce a Persian script, then ElevenLabs text-to-speech to produce an MP3. Configure `OPENAI_API_KEY`, `ELEVENLABS_API_KEY`, and `ELEVENLABS_VOICE_ID`; optional male voice and model settings are documented in `.env.example`. Missing credentials cause a clear failed job; no fake output is presented as completed.

SQLite databases and MP3s use `/data`. Production must mount durable storage or configure a durable database/object-storage adapter. Existing Render free services currently have no persistent disk attached, so container-local SQLite and audio are not durable across service replacement.

Auth currently issues HMAC-signed bearer tokens. Gateway forwards the Authorization header. Before public launch, add shared signature verification at Gateway and independent service-level user ownership checks. Provider secrets belong only in backend environment settings.
