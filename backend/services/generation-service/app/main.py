"""AVA Generation Service — emergency restore shell (v1.9.5-safe)."""
from __future__ import annotations
import os
from fastapi import FastAPI

app = FastAPI(title="Ava Generation Service", version="1.9.5-safe")

@app.get("/health")
def health():
    return {
        "service": "generation-service",
        "status": "ok",
        "version": "1.9.5-safe",
        "note": "Emergency shell; full runtime restore in progress",
        "agent_configured": bool(os.getenv("AVA_AGENT_URL") and os.getenv("AVA_AGENT_SERVICE_KEY")),
        "openai_configured": bool(os.getenv("OPENAI_API_KEY")),
        "elevenlabs_configured": bool(os.getenv("ELEVENLABS_API_KEY")),
        "script_provider": "pending_restore",
        "audio_provider": "pending_restore",
        "mode": "safe",
        "duration_minutes": {"min": 20, "max": 60},
        "free_generation_available": False,
    }

@app.get("/readiness")
def readiness():
    return {"service": "generation-service", "status": "not_ready", "reason": "runtime_restore_in_progress"}
