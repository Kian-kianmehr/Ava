import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

SERVICES = {
    "auth": os.getenv("AUTH_SERVICE_URL", "http://auth-service:8001"),
    "podcasts": os.getenv("PODCAST_SERVICE_URL", "http://podcast-service:8002"),
    "voices": os.getenv("VOICE_SERVICE_URL", "http://voices-service:8003"),
    "sources": os.getenv("SOURCE_SERVICE_URL", "http://sources-service:8004"),
    "generation": os.getenv("GENERATION_SERVICE_URL", "http://generation-service:8005"),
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
