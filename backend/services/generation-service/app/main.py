from fastapi import FastAPI, HTTPException

app = FastAPI(title="Ava Generation Service", version="0.1.0")

@app.get("/health")
async def health():
    return {"service": "generation-service", "status": "ok", "provider_connected": False}

@app.get("/contract")
async def contract():
    return {"service": "generation", "planned_endpoints": ["POST /jobs", "GET /jobs/{job_id}", "POST /jobs/{job_id}/cancel"], "status": "provider-adapter-and-queue-not-connected"}

@app.post("/jobs", status_code=501)
async def create_job():
    raise HTTPException(status_code=501, detail="Audio generation provider is not configured yet. This endpoint will be enabled after provider and queue integration.")
