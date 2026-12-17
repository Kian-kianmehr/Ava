from app.main import validate_generated_script
from app.local_script import local_persian_script


def test_rejects_short_script_for_minimum_episode():
    issues = validate_generated_script("این یک متن کوتاه است.", 20)
    assert any(issue.startswith("script too short:") for issue in issues)


def test_rejects_meta_template_prose():
    text = ("پاسخ پایه باید مستقیم باشد. سازوکار یعنی بگوییم. " * 1200)
    issues = validate_generated_script(text, 20)
    assert "meta-instruction/template prose detected" in issues


def test_rejects_repeated_sentences():
    text = ("این جمله برای آزمایش تکرار نوشته شده است. " * 1200)
    issues = validate_generated_script(text, 20)
    assert "repeated sentences detected" in issues


def test_unknown_topic_never_uses_generic_meta_template():
    try:
        local_persian_script({"topic": "موضوع کاملاً ناشناخته", "duration_minutes": 20})
    except RuntimeError as exc:
        assert "محتوای محلی" in str(exc)
    else:
        raise AssertionError("unknown topics must not receive generic template content")


def test_seeded_local_script_is_not_misrepresented_as_full_episode():
    script = local_persian_script({"topic": "چرا انسان خواب می‌بیند؟", "duration_minutes": 20})
    issues = validate_generated_script(script, 20)
    assert any(issue.startswith("script too short:") for issue in issues)
