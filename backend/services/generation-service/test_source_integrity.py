from pathlib import Path

APP_DIR = Path("app")


def test_generation_main_is_plain_python_source():
    source = (APP_DIR / "main.py").read_text(encoding="utf-8")
    assert len(source) > 30_000
    assert 'VERSION = "1.9.13"' in source
    assert 'os.getenv("AVA_ALLOW_TEMPLATE_FALLBACK", "true")' in source
    assert "minimum_words = max(220, duration_minutes * 18)" in source
    assert "zlib.decompress" not in source


def test_payload_boot_artifacts_are_absent():
    forbidden_prefixes = ("main_payload", "main_pa_", "main_pb_")
    forbidden_suffixes = (".z64", ".part")
    leftovers = [
        path.name
        for path in APP_DIR.iterdir()
        if path.name.startswith(forbidden_prefixes)
        or path.name.endswith(forbidden_suffixes)
    ]
    assert leftovers == []


def test_dockerfile_builds_only_from_checked_in_source():
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8").lower()
    assert "curl" not in dockerfile
    assert "35db4491d7814b895b6c6747149671e4099d6353" not in dockerfile
    assert "compileall" in dockerfile
    assert "uvicorn app.main:app" in dockerfile
