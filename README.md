# Ava

Ava is a Persian-first personalized podcast builder. The React + TypeScript + Vite frontend talks only to the FastAPI API Gateway. Backend microservices provide auth, podcast projects, sources, voice catalog, and real generation orchestration.

## Frontend

- Install: `npm install`
- Configure `VITE_API_BASE_URL` to the public API Gateway URL (see `.env.example`)
- Run: `npm run dev`
- Build: `npm run build`
- API client tests: `npm test`

## Backend

See [backend README](backend/README.md) and [environment example](backend/.env.example). Run the stack with Docker Compose. The generation service now has a no-key MVP fallback: it creates a Persian conceptual podcast script from a topic and renders it with Microsoft Edge's Persian neural voices (`fa-IR-DilaraNeural` / `fa-IR-FaridNeural`). With OpenAI and ElevenLabs credentials configured, it uses those higher-quality providers instead. The no-key script is a structured topic exploration, not fact-checked research; provide sources or configure research-capable providers for factual episodes.

## Deployment caveat

Render service definitions are in `render.yaml`. The Ava frontend and backend microservices are deployed on Render from `master`. SQLite/audio paths currently use the service filesystem. Render free instances have ephemeral storage, so generated audio and job history can be lost on redeploy/restart; persistent disk or external database/object storage is needed for durable production history.
