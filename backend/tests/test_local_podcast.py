import asyncio
import sys
from pathlib import Path

import importlib.util\n\n_SCRIPT_PATH = Path(__file__).resolve().parents[1] / 'services/generation-service/app/local_script.py'\n_SPEC = importlib.util.spec_from_file_location('ava_local_script', _SCRIPT_PATH)\n_LOCAL_SCRIPT = importlib.util.module_from_spec(_SPEC)\n_SPEC.loader.exec_module(_LOCAL_SCRIPT)\nlocal_persian_script = _LOCAL_SCRIPT.local_persian_script
_SERVICE_DIR = Path(__file__).resolve().parents[1] / 'services/generation-service'\nsys.path.insert(0, str(_SERVICE_DIR))\n_MAIN_SPEC = importlib.util.spec_from_file_location('ava_generation_main', _SERVICE_DIR / 'app/main.py')\ngeneration = importlib.util.module_from_spec(_MAIN_SPEC)\n_MAIN_SPEC.loader.exec_module(generation)


def test_local_script_is_topic_specific_and_duration_sized():
    request = {"topic": "فلسفه ذهن", "duration_minutes": 20}
    script = local_persian_script(request)
    assert "فلسفه ذهن" in script
    assert len(script.split()) >= 20 * 115
    assert "شروع از یک پرسش ساده" in script
    assert "پایان و ادامه مسیر" in script


def test_local_script_scales_to_requested_duration():
    short = local_persian_script({"topic": "هوش مصنوعی", "duration_minutes": 20})
    long = local_persian_script({"topic": "هوش مصنوعی", "duration_minutes": 40})
    assert len(long.split()) > len(short.split()) + 1500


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
    audio = asyncio.run(generation.audio_provider("متن پادکست", "fa-male"))
    assert audio.startswith(b"ID3")
    assert captured["voice"] == "fa-IR-FaridNeural"
    assert captured["text"] == "متن پادکست"
