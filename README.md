# Ava

Ava is a Persian-first personalized podcast builder. The React + TypeScript + Vite frontend talks only to the FastAPI API Gateway. Backend microservices provide auth, podcast projects, sources, voice catalog, and real generation orchestration.

## Frontend

- Install: `npm install`
- Configure `VITE_API_BASE_URL` to the public API Gateway URL (see `.env.example`)
- Run: `npm run dev`
- Build: `npm run build`
- API client tests: `npm test`

## Backend

See [backend README](backend/README.md) and [environment example](backend/.env.example). Run the stack with Docker Compose. Real podcast generation requires OpenAI and ElevenLabs credentials; the service reports failures when credentials are missing rather than returning mock audio.

## Deployment caveat

Render service definitions are in `render.yaml`. The currently provisioned Render services are on the previous backend foundation branch; this integration branch is not deployed yet. SQLite/audio paths need durable mounted storage or external DB/object storage for production persistence. Render's existing free services have no persistent disk configured.
