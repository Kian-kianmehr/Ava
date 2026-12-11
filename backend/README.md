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

## Authentication configuration
- Email/password endpoints: `/auth/register`, `/auth/login`, `/auth/me`.
- Google Identity Services sends a Google ID credential to `POST /auth/google`; the auth service validates it against Google's tokeninfo endpoint and checks the configured client audience, issuer and verified email.
- Set `VITE_GOOGLE_CLIENT_ID` in the frontend build environment and the same `GOOGLE_CLIENT_ID` in the auth-service environment. In Google Cloud Console, configure an OAuth Web application and add authorized JavaScript origins `https://ava-podcast-maker.onrender.com` and `http://localhost:5173`. This Google Identity Services credential flow does not use a redirect URI.
- Password reset uses single-use SHA-256 hashed reset tokens with a 30-minute expiration. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, and `FRONTEND_URL`. Requests always return a generic response to avoid account enumeration. If SMTP is missing or mail delivery fails, the response intentionally does not expose account existence; reset email delivery is not operational until SMTP is correctly configured.
- Google login and reset links must be tested after setting real provider credentials. Never commit OAuth secrets or SMTP passwords.
