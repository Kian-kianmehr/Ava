from fastapi import FastAPI

app = FastAPI(title="Ava Voices Service", version="0.1.0")

@app.get("/health")
async def health():
    return {"service": "voices-service", "status": "ok"}

@app.get("/contract")
async def contract():
    return {"service": "voices", "planned_endpoints": ["GET /catalog", "GET /catalog/{voice_id}", "GET /providers"], "status": "provider-agnostic"}
