"""Internal generate adapter for Rust durable orchestration (experimental)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

router = APIRouter()


class InternalGenerateBody(BaseModel):
    job_id: str
    request: dict


def verify_internal_token(x_service_token: str | None) -> None:
    expected = os.getenv("INTERNAL_SERVICE_TOKEN", "").strip()
    if expected and (x_service_token or "") != expected:
        raise HTTPException(401, "invalid internal service token")


def register_internal_routes(
    app,
    *,
    script_provider,
    audio_provider,
    audio_dir: Path,
) -> None:
    @app.post("/internal/generate")
    async def internal_generate(
        body: InternalGenerateBody,
        x_service_token: str | None = Header(default=None, alias="X-Service-Token"),
    ) -> dict[str, Any]:
        verify_internal_token(x_service_token)
        req = body.request if isinstance(body.request, dict) else {}
        if not req.get("topic"):
            raise HTTPException(400, "request.topic is required")
        try:
            scripts = await script_provider(req, jid=None)
            display = scripts.get("display_script") or scripts.get("script") or ""
            tts = scripts.get("tts_script") or display
            if not tts or len(str(tts).strip()) < 50:
                raise RuntimeError("script provider returned empty script")
            audio = await audio_provider(tts, req, jid=None)
            if not audio or len(audio) < 2048:
                raise RuntimeError("audio provider returned empty audio")
            key = f"jobs/{body.job_id}/final.mp3"
            out_path = audio_dir / body.job_id
            out_path.mkdir(parents=True, exist_ok=True)
            file_path = out_path / "final.mp3"
            file_path.write_bytes(audio)
            return {
                "job_id": body.job_id,
                "script": display,
                "tts_script": tts,
                "source": scripts.get("source"),
                "audio_storage_key": key,
                "audio_bytes": len(audio),
                "local_path": str(file_path),
            }
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(500, f"internal generate failed: {str(exc)[:500]}") from exc
