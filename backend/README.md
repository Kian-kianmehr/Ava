# Ava Backend — Microservices Foundation

Ava backend is being built as independently deployable services. This PR establishes the service boundaries, local orchestration, gateway routing, and health endpoints. It is intentionally the infrastructure/API foundation—not a fake podcast-generation implementation.

## Services

- **API Gateway** — single frontend entry point; routes requests to internal services.
- **Auth** — identity and token lifecycle (initial service boundary; endpoints to follow).
- **Podcast** — podcast projects, configuration, and lifecycle (initial service boundary).
- **Voices** — voice catalog and provider abstraction (initial service boundary).
- **Sources** — source material ingestion and metadata (initial service boundary).
- **Generation** — orchestration boundary for audio generation (provider integration not implemented yet).

Each service has its own folder, Dockerfile, environment, and health endpoint. Internal services are not exposed directly to the host; only the gateway is.

## Run locally

```bash
cp .env.example .env
docker compose -f backend/docker-compose.yml up --build
```

Gateway: http://localhost:8000  
Health: http://localhost:8000/health  
OpenAPI: http://localhost:8000/docs

## Architecture principles

- Services own their data and API contracts; avoid cross-service database writes.
- Gateway is the public edge; service-to-service traffic uses Docker DNS.
- Async work (audio generation, source processing) should use a queue and job status API, not block HTTP requests.
- Provider credentials stay server-side in environment/secrets, never in the browser.
- Add authentication, persistence, observability, and real provider adapters in subsequent steps.

## Current limitations

This foundation only exposes service health and gateway routing. Podcast persistence, user auth, voice provider integrations, source processing, and actual audio generation are not implemented yet.
