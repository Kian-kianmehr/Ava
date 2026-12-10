from fastapi import FastAPI

app = FastAPI(title="Ava Podcast Service", version="0.1.0")

@app.get("/health")
async def health():
    return {"service": "podcast-service", "status": "ok"}

@app.get("/contract")
async def contract():
    return {
        "service": "podcasts",
        "planned_endpoints": ["POST /projects", "GET /projects", "GET /projects/{id}", "PATCH /projects/{id}", "DELETE /projects/{id}"],
        "owns": ["podcast project metadata", "user configuration", "project lifecycle"],
        "status": "contract-first",
    }
