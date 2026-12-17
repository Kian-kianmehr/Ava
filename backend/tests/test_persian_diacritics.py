"""Persian pronunciation pipeline regression tests."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SERVICE_DIR = Path(__file__).resolve().parents[1] / "services/generation-service"
_SPEC = importlib.util.spec_from_file_location(
    "ava_persian_normalize", _SERVICE_DIR / "app/persian_normalize.py"
)
_norm = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_norm)

SAMPLE_DISPLAY = (
    "سلام، امروز دربارهٔ زندگی و دانایی گفت‌وگو می‌کنیم. "
    "این موضوع به تجربهٔ روزانهٔ ما مربوط است. "
    "در این قسمت تلاش می‌کنیم مفهوم را روشن‌تر و دقیق‌تر بررسی کنیم."
)
SAMPLE_TTS = (
    "سَلام، اِمروز دَربارِهٔ زِندگی و دانایی گُفت‌وگو می‌کُنیم. "
    "این مَوضوع بِه تَجرِبِهٔ روزانِهٔ ما مَربوط اَست. "
    "دَر این قِسمَت تَلاش می‌کُنیم مَفهوم را روشَن‌تَر و دَقیق‌تَر بَررَسی کُنیم."
)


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
        _norm.validate_script_pair(
            SAMPLE_DISPLAY, SAMPLE_TTS.replace("دانایی", "اقتصاد")
        )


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
    audio = asyncio.run(
        generation.audio_provider(SAMPLE_TTS, {"voice_id": "fa-male", "speakers": 1})
    )
    assert audio.startswith(b"ID3")
    assert captured
    assert any("سَلام" in chunk for chunk in captured)
    assert all(
        _norm.has_persian_diacritics(chunk)
        for chunk in captured
        if any(ch.isalpha() for ch in chunk)
    )


def test_arabic_to_persian_characters():
    raw = "يك كتاب جديد"
    out = _norm.normalize_persian(raw)
    assert "ی" in out and "ک" in out
    assert "ي" not in out and "ك" not in out


def test_half_space_does_not_split_real_words():
    out = _norm.normalize_persian("دختر بهتر دفتر چتر متر کشور کتابها")
    for word in ("دختر", "بهتر", "دفتر", "چتر", "متر", "کشور", "کتابها"):
        assert word in out
    assert "دخ‌تر" not in out
    assert "به‌تر" not in out
    assert "دف‌تر" not in out


def test_half_space_joins_separated_suffix_only():
    out = _norm.normalize_persian("می رود و نمی آید کتاب ها و بزرگ ترین")
    assert "می‌رود" in out or "می‌" in out
    assert "نمی‌" in out
    assert "کتاب‌ها" in out
    assert "بزرگ‌ترین" in out


def test_repeated_spaces_and_punctuation():
    raw = "سلام،   دنیا؟بله"
    out = _norm.normalize_persian(raw)
    assert "  " not in out


def test_integer_expansion():
    out = _norm.normalize_tts_script("تعداد 25 نفر")
    assert "بیست و پنج" in out
    assert "25" not in out


def test_percent_expansion():
    out = _norm.normalize_tts_script("دقت مدل 87% بود")
    assert "هشتاد و هفت درصد" in out


def test_decimal_expansion():
    out = _norm.normalize_tts_script("عدد 3.14 مهم است")
    assert "ممیز" in out
    assert "سه" in out


def test_year_expansion():
    out = _norm.normalize_tts_script("در سال 1402 و سال 2024")
    assert "چهارصد" in out
    assert "بیست و چهار" in out


def test_currency_expansion():
    out = _norm.normalize_tts_script("قیمت 1500 تومان و 20 دلار")
    assert "تومان" in out
    assert "دلار" in out


def test_persian_digits_normalized():
    out = _norm.normalize_tts_script("عدد ۱۲۳")
    assert "صد" in out or "بیست" in out


def test_lexicon_chatgpt_openai():
    out = _norm.normalize_tts_script("ابزار ChatGPT از OpenAI است")
    assert "چت جی‌پی‌تی" in out
    assert "اوپن اِی‌آی" in out
    assert "ChatGPT" not in out


def test_lexicon_programming_stack():
    out = _norm.normalize_tts_script(
        "با Python و JavaScript و TypeScript و FastAPI یک API ساختیم"
    )
    assert "پایتون" in out
    assert "جاوااسکریپت" in out
    assert "تایپ‌اسکریپت" in out
    assert "اِی‌پی‌آی" in out


def test_lexicon_common_acronyms():
    out = _norm.normalize_tts_script("LLM و TTS و NLP و GPU و SQL")
    assert "اِل‌اِل‌اِم" in out
    assert "تی‌تی‌اِس" in out
    assert "جی‌پی‌یو" in out


def test_lexicon_does_not_destroy_persian_words():
    out = _norm.normalize_tts_script("این یک متن فارسی عادی بدون اصطلاح انگلیسی است")
    assert "اِی‌پی‌آی" not in out


def test_lexicon_size_is_substantial():
    assert _norm.lexicon_size() >= 80


def test_basic_tashkeel_marks_high_frequency_words():
    text = "در این کتاب از زندگی و تجربه حرف می‌زنیم"
    marked = _norm.apply_basic_tashkeel(text)
    assert _norm.has_persian_diacritics(marked)


def test_free_paired_scripts_display_clean_tts_marked():
    pair = _norm.free_paired_scripts(SAMPLE_DISPLAY)
    assert not _norm.has_persian_diacritics(pair["display_script"])
    assert _norm.has_persian_diacritics(pair["tts_script"])
    assert "زندگی" in pair["display_script"]


def test_basic_tashkeel_does_not_double_mark():
    already = "دَر این کتاب"
    again = _norm.apply_basic_tashkeel(already)
    assert "دََر" not in again


def test_prepare_for_tts_short_text_single_chunk():
    chunks = _norm.prepare_for_tts("سلام دنیا.")
    assert len(chunks) == 1


def test_prepare_for_tts_respects_sentence_boundaries():
    long = " ".join([f"جمله شماره {i} در مورد موضوع مهم است." for i in range(1, 40)])
    chunks = _norm.prepare_for_tts(long, max_chunk_chars=200)
    assert len(chunks) > 1
    for c in chunks:
        assert c.strip()


def test_mixed_technical_sentence():
    raw = (
        "در سال 1402 تیم ما با استفاده از Python و FastAPI یک سرویس TTS ساخت "
        "که دقت آن حدود 92% بود و روی GPU اجرا می‌شد."
    )
    out = _norm.normalize_tts_script(raw)
    assert "پایتون" in out
    assert "تی‌تی‌اِس" in out
    assert "درصد" in out
    assert "جی‌پی‌یو" in out
    assert "1402" not in out


def test_display_never_exposes_internal_marks_from_free_path():
    pair = _norm.free_paired_scripts(
        "سلام. امروز درباره هوش مصنوعی و یادگیری ماشین صحبت می‌کنیم."
    )
    display = pair["display_script"]
    assert not _norm.has_persian_diacritics(display)
