# Ava MVP: production architecture and release checklist

## Product boundary

The MVP supports account registration with email verification, login and password reset; authenticated podcast projects; private/public visibility; asynchronous generation jobs; script output; Persian MP3 generation; and a personal podcast library plus public discovery feed.

A successful Render deploy or a green health endpoint is not proof of a complete user journey. The release gate is an end-to-end smoke test from a verified account through generation and audio playback.

## Runtime architecture

- React/Vite static frontend: Studio wizard, auth routes, library, public feed and audio player.
- FastAPI API Gateway: one browser-facing origin, CORS and routing to internal service APIs.
- Auth service: password hashing, signed expiring JWTs, verification/reset tokens and IP/email rate limits.
- Podcast service: project metadata, ownership checks and public/private feed.
- Generation service: user-owned jobs, status/progress, cancellation, script provider orchestration and Persian MP3 output.
- Ava Agent (separate repository/service): request analysis, optional research, outline, script generation, evidence-aware audit, quality review and bounded revision.
- Supabase PostgreSQL: intended durable source of truth. Current deployed service code still uses SQLite; the Supabase core schema is prepared but not wired into runtime.
- Audio storage: generation service currently writes local files. A persistent disk or object storage is required for reliable production audio retention.

## Provider modes (honest product behavior)

- **Full AI mode:** Ava Agent or OpenAI credentials are configured. Agent research additionally needs Tavily. AI output and research availability must be checked through the service readiness endpoint.
- **Demo fallback:** without an AI provider, a topic-based Persian script template and Edge TTS can still produce a sample MP3. This is not researched or equivalent to AI-generated long-form content.
- **Premium voice:** ElevenLabs requires its API key and a valid voice ID. Edge TTS is the default fallback.

Generation service endpoints:
- `GET /health`: lightweight process/provider configuration summary.
- `GET /readiness`: reports demo vs full-AI mode and missing optional provider configuration, without exposing secrets.
- `POST /jobs`, `GET /jobs/{id}`, `POST /jobs/{id}/cancel`, `GET /jobs/{id}/audio`: generation lifecycle.

## Production secrets (Render Environment)

Set secrets directly in Render, never commit them or paste them into chat:
- Auth service: a unique strong `JWT_SECRET` (32+ characters), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`.
- Agent: `SERVICE_API_KEY`, `OPENAI_API_KEY`, optional `TAVILY_API_KEY`, and `ELEVENLABS_API_KEY` / `ELEVENLABS_VOICE_ID` for audio.
- Ava generation: matching `AVA_AGENT_URL` and `AVA_AGENT_SERVICE_KEY`; OpenAI credentials only if direct fallback is desired; ElevenLabs key/voice for premium voice.

## Release smoke test

1. Open the production frontend and verify `/login` and `/register` load directly (refresh included).
2. Register with a test email; confirm email delivery, click verification link, then login.
3. Verify `/me` works with the issued token; invalid and expired tokens must be rejected.
4. Create a private 20-minute podcast project; verify it appears only in the owner's library.
5. Create a public project; ensure it appears in public discovery only after completed status.
6. Start a generation job; poll status and verify completion, script length/language, MP3 size and authenticated audio playback.
7. Verify a private audio URL is not accessible through the public audio route; verify another user cannot read, update or delete the project/job.
8. Test cancel, provider timeout/failure, empty audio, and retry behavior.
9. Confirm audio and user/project/job data survive service restart/redeploy.
10. Review logs and provider readiness; don't label template fallback as AI research or factual verification.

## Known release blockers before claiming production-ready

- SMTP provider credentials and an end-to-end delivery test.
- OpenAI credentials for real AI script generation; Tavily for live research; ElevenLabs credentials if premium voice is a product requirement.
- Runtime migration from service-local SQLite to Supabase/Postgres and schema compatibility tests.
- Persistent audio object storage (or verified persistent Render disk) and signed/authorized playback.
- A durable queue/worker design: the current generation service uses in-process background tasks and local SQLite, not a distributed queue.
- Full browser/API smoke tests against production, including auth ownership and public/private privacy.

These are deliberately explicit so the product can be demoed safely without overstating readiness.