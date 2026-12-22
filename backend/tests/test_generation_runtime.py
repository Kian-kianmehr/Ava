import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient


def _load():
    import importlib.util
    from pathlib import Path

    service = Path(__file__).resolve().parents[1] / "services/generation-service/app/main.py"
    spec = importlib.util.spec_from_file_location("ava_generation_runtime", service)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


generation = _load()


def _id3(payload: bytes) -> bytes:
    size = 4
    header = b"ID3\x03\x00\x00" + bytes([
        (size >> 21) & 0x7F,
        (size >> 14) & 0x7F,
        (size >> 7) & 0x7F,
        size & 0x7F,
    ])
    return header + b"TAG!" + payload


def test_join_mp3_keeps_only_the_first_id3_tag():
    first = _id3(b"\xff\xfb" + b"a" * 80)
    second = _id3(b"\xff\xfb" + b"b" * 80)
    joined = generation.join_mp3_segments([first, second])
    assert joined.startswith(b"ID3")
    assert joined.count(b"ID3") == 1
    assert b"\xff\xfb" + b"b" in joined


def test_playable_pair_does_not_drop_a_long_script_for_missing_tashkeel():
    sentence = "این توضیح سازوکار واقعی موضوع است و مثال تازه‌ای به آن اضافه می‌کند. "
    script = sentence * 40
    display, tts = generation._ensure_playable_pair(script, script)
    assert len(display.split()) >= 200
    assert len(tts.split()) >= 200
    assert "سازوکار" in display


def test_duplicate_submission_reuses_the_running_job(monkeypatch, tmp_path):
    monkeypatch.setattr(generation, "DB", str(tmp_path / "jobs.sqlite3"))
    monkeypatch.setattr(generation, "JOB_STORE_URL", "")
    monkeypatch.setattr(generation, "user_id", lambda _auth: "user-1")

    async def noop(_jid, _authorization=""):
        return None

    monkeypatch.setattr(generation, "process_job", noop)
    client = TestClient(generation.app)
    body = {
        "topic": "چرا ستاره‌ها چشمک می‌زنند؟",
        "duration_minutes": 20,
        "format": "مستند",
        "tone": "هوشمند",
        "audience": "عموم",
        "speakers": 1,
        "voice_id": "fa-default",
        "sources": [],
    }
    headers = {"Authorization": "Bearer test"}
    first = client.post("/jobs", json=body, headers=headers)
    second = client.post("/jobs", json=body, headers=headers)
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["idempotent"] is True


def test_health_reports_free_template_fallback_by_default(monkeypatch):
    monkeypatch.setattr(generation, "TEMPLATE_FALLBACK_ENABLED", True)
    client = TestClient(generation.app)
    body = client.get("/health").json()
    assert body["version"] == "1.9.13"
    assert body["free_generation_available"] is True
    assert body["template_fallback_enabled"] is True


def test_template_fallback_can_be_explicitly_disabled(monkeypatch):
    monkeypatch.setattr(generation, "TEMPLATE_FALLBACK_ENABLED", False)
    client = TestClient(generation.app)
    body = client.get("/health").json()
    assert body["template_fallback_enabled"] is False


def test_agent_auth_failure_is_visible_when_openai_is_absent(monkeypatch):
    monkeypatch.setenv("AVA_AGENT_URL", "https://agent.test")
    monkeypatch.setenv("AVA_AGENT_SERVICE_KEY", "secret")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.setenv("AVA_ALLOW_TEMPLATE_FALLBACK", "false")

    class FakeResponse:
        status_code = 401
        text = "unauthorized"

        def raise_for_status(self):
            request = httpx.Request("POST", "https://agent.test/v1/jobs")
            response = httpx.Response(401, request=request, text=self.text)
            raise httpx.HTTPStatusError("unauthorized", request=request, response=response)

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            assert kwargs["headers"]["X-Service-Key"] == "secret"
            assert kwargs["headers"]["Authorization"] == "Bearer secret"
            return FakeResponse()

    monkeypatch.setattr(generation.httpx, "AsyncClient", FakeClient)
    with pytest.raises(RuntimeError, match="AGENT_AUTH_FAILED"):
        asyncio.run(generation.script_provider({
            "topic": "چرا انسان خواب می‌بیند؟",
            "duration_minutes": 20,
            "format": "مستند",
            "tone": "روشن",
            "audience": "عموم",
            "speakers": 1,
            "voice_id": "fa-default",
            "sources": [],
        }))
