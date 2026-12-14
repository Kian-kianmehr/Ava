import importlib.util
from pathlib import Path
import pytest

_SERVICE_DIR = Path(__file__).resolve().parents[1] / "services/generation-service"
_SPEC = importlib.util.spec_from_file_location("ava_persian_normalize", _SERVICE_DIR / "app/persian_normalize.py")
_norm = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_norm)

SAMPLE_DISPLAY = "سلام، امروز دربارهٔ زندگی و دانایی گفت‌وگو می‌کنیم. این موضوع به تجربهٔ روزانهٔ ما مربوط است. در این قسمت تلاش می‌کنیم مفهوم را روشن‌تر و دقیق‌تر بررسی کنیم."
SAMPLE_TTS = "سَلام، اِمروز دَربارِهٔ زِندگی و دانایی گُفت‌وگو می‌کُنیم. این مَوضوع بِه تَجرِبِهٔ روزانِهٔ ما مَربوط اَست. دَر این قِسمَت تَلاش می‌کُنیم مَفهوم را روشَن‌تَر و دَقیق‌تَر بَررَسی کُنیم."

def test_tts_normalization_preserves_contextual_diacritics():
    normalized = _norm.normalize_tts_script(SAMPLE_TTS)
    assert _norm.has_persian_diacritics(normalized)
    assert "سَلام" in normalized
    assert "".join(_norm.prepare_for_tts(normalized)) == normalized

def test_display_script_is_clean_but_tts_script_remains_vowelled():
    display = _norm.normalize_display_script(SAMPLE_TTS)
    tts = _norm.normalize_tts_script(SAMPLE_TTS)
    assert not _norm.has_persian_diacritics(display)
    assert _norm.has_persian_diacritics(tts)

def test_validate_pair_accepts_same_content_with_tashkeel():
    result = _norm.validate_script_pair(SAMPLE_DISPLAY, SAMPLE_TTS, min_coverage=0.2)
    assert result["content_similarity"] > 0.985
    assert result["diacritic_coverage"] >= 0.2

def test_validate_pair_rejects_unvowelled_tts():
    with pytest.raises(ValueError, match="no Persian diacritics|coverage"):
        _norm.validate_script_pair(SAMPLE_DISPLAY, SAMPLE_DISPLAY)

def test_validate_pair_rejects_content_mismatch():
    with pytest.raises(ValueError, match="mismatch"):
        _norm.validate_script_pair(SAMPLE_DISPLAY, SAMPLE_TTS.replace("دانایی", "اقتصاد"))

def test_diacritics_survive_audio_segmentation_and_reach_tts(monkeypatch):
    import asyncio
    import importlib.util
    captured = []
    main_spec = importlib.util.spec_from_file_location(
        "ava_generation_for_diacritics_test", _SERVICE_DIR / "app/main.py"
    )
    generation = importlib.util.module_from_spec(main_spec)
    main_spec.loader.exec_module(generation)

    async def fake_synthesize(text, voice, output_dir):
        captured.append(text)
        return b"ID3" + b"x" * 3000

    monkeypatch.setattr(generation, "synthesize_edge_with_retry", fake_synthesize)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    audio = asyncio.run(generation.audio_provider(
        SAMPLE_TTS, {"voice_id": "fa-male", "speakers": 1}
    ))
    assert audio.startswith(b"ID3")
    assert captured
    assert any("سَلام" in chunk for chunk in captured)
    assert all(_norm.has_persian_diacritics(chunk) for chunk in captured if any(ch.isalpha() for ch in chunk))
