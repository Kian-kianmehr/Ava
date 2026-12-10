from fastapi import FastAPI

app = FastAPI(title="Ava Auth Service", version="0.1.0")

@app.get("/health")
async def health():
    return {"service": "auth-service", "status": "ok"}

@app.get("/contract")
async def contract():
    return {"service": "auth", "planned_endpoints": ["POST /register", "POST /login", "POST /refresh", "GET /me"], "status": "contract-first"}
