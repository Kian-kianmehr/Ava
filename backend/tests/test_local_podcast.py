import asyncio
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


def test_local_script_is_topic_specific_and_duration_sized():
    request = {"topic": "فلسفه ذهن", "duration_minutes": 20}
    script = local_persian_script(request)
    assert "فلسفه ذهن" in script
    assert len(script.split()) >= 20 * 115
    assert "شروع و طرح مسئله" in script
    assert "خداحافظی" in script


def test_local_script_scales_to_requested_duration():
    short = local_persian_script({"topic": "هوش مصنوعی", "duration_minutes": 20})
    long = local_persian_script({"topic": "هوش مصنوعی", "duration_minutes": 40})
    assert len(long.split()) > len(short.split()) + 1000


def test_audio_provider_uses_persian_neural_voice_without_vendor_key(monkeypatch, tmp_path):
    monkeypatch.setattr(generation, "AUDIO_DIR", tmp_path)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    captured = {}

    class FakeCommunicate:
        def __init__(self, text, voice, **kwargs):
            captured["text"] = text
            captured["voice"] = voice

        async def save(self, path):
            Path(path).write_bytes(b"ID3" + b"x" * 3000)

    monkeypatch.setattr(generation.edge_tts, "Communicate", FakeCommunicate)
    audio = asyncio.run(generation.audio_provider("متن پادکست", {"voice_id": "fa-male", "speakers": 1}))
    assert audio.startswith(b"ID3")
    assert captured["voice"] == "fa-IR-FaridNeural"
    assert captured["text"] == "متن پادکست"
