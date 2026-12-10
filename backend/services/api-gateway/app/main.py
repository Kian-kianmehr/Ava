import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

def service_url(name: str, default: str) -> str:
    value = os.getenv(name, default).rstrip("/")
    return value if "://" in value else f"http://{value}"

SERVICES = {
    "auth": service_url("AUTH_SERVICE_URL", "http://auth-service:8001"),
    "podcasts": service_url("PODCAST_SERVICE_URL", "http://podcast-service:8002"),
    "voices": service_url("VOICE_SERVICE_URL", "http://voices-service:8003"),
    "sources": service_url("SOURCE_SERVICE_URL", "http://sources-service:8004"),
    "generation": service_url("GENERATION_SERVICE_URL", "http://generation-service:8005"),
}
client: httpx.AsyncClient | None = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    global client
    client = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=3.0))
    yield
    await client.aclose()

app = FastAPI(title="Ava API Gateway", version="0.1.0", lifespan=lifespan)

@app.get("/health")
async def health():
    return {"service": "api-gateway", "status": "ok", "routes": list(SERVICES)}

@app.api_route("/{service}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy(service: str, path: str, request: Request):
    base = SERVICES.get(service)
    if not base:
        raise HTTPException(status_code=404, detail="Unknown service route")
    url = f"{base}/{path}"
    assert client is not None
    try:
        upstream = await client.request(
            request.method,
            url,
            params=request.query_params,
            content=await request.body(),
            headers={k: v for k, v in request.headers.items() if k.lower() not in {"host", "content-length"}},
        )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Upstream service unavailable: {service}") from exc
    headers = {k: v for k, v in upstream.headers.items() if k.lower() not in {"content-encoding", "transfer-encoding", "connection"}}
    return Response(content=upstream.content, status_code=upstream.status_code, headers=headers)
