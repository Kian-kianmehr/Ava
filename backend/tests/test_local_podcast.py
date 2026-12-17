import asyncio
import pytest
import importlib.util
from pathlib import Path

_SERVICE_DIR = Path(__file__).resolve().parents[1] / "services/generation-service"
_SCRIPT_SPEC = importlib.util.spec_from_file_location(
    "ava_local_script", _SERVICE_DIR / "app/local_script.py"
)
_SCRIPT_MODULE = importlib.util.module_from_spec(_SCRIPT_SPEC)
_SCRIPT_SPEC.loader.exec_module(_SCRIPT_MODULE)
local_persian_script = _SCRIPT_MODULE.local_persian_script

_MAIN_SPEC = importlib.util.spec_from_file_location(
    "ava_generation_main", _SERVICE_DIR / "app/main.py"
)
generation = importlib.util.module_from_spec(_MAIN_SPEC)
_MAIN_SPEC.loader.exec_module(generation)


def test_local_script_refuses_unresearched_unknown_topic():
    with pytest.raises(RuntimeError, match="محتوای محلی"):
        local_persian_script({"topic": "فلسفه ذهن", "duration_minutes": 20})


def test_seeded_local_script_never_pads_to_fake_episode_duration():
    short = local_persian_script({"topic": "هوش مصنوعی", "duration_minutes": 20})
    long = local_persian_script({"topic": "هوش مصنوعی", "duration_minutes": 40})
    assert "هوش مصنوعی" in short
    assert len(long.split()) <= len(short.split()) + 100
    issues = generation.validate_generated_script(short, 20)
    assert any(issue.startswith("script too short:") for issue in issues)

def test_audio_provider_uses_persian_neural_voice_without_vendor_key(monkeypatch, tmp_path):
    monkeypatch.setattr(generation, "AUDIO_DIR", tmp_path)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    captured = {}

    async def fake_synthesize(text, voice, output_dir):
        captured["text"] = text
        captured["voice"] = voice
        return b"ID3" + b"x" * 3000

    monkeypatch.setattr(generation, "synthesize_edge_with_retry", fake_synthesize)
    audio = asyncio.run(generation.audio_provider("متن پادکست", {"voice_id": "fa-male", "speakers": 1}))
    assert audio.startswith(b"ID3")
    assert captured["voice"] == "fa-IR-FaridNeural"
    assert captured["text"] == "متن پادکست"
