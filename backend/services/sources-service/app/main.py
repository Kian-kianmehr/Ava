from fastapi import FastAPI

app = FastAPI(title="Ava Sources Service", version="0.1.0")

@app.get("/health")
async def health():
    return {"service": "sources-service", "status": "ok"}

@app.get("/contract")
async def contract():
    return {"service": "sources", "planned_endpoints": ["POST /sources", "GET /sources/{source_id}", "DELETE /sources/{source_id}"], "status": "ingestion-pipeline-not-implemented"}
