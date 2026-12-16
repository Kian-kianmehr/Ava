"""AVA Generation Service entry (experimental branch).

Loads the production main implementation from the local package files if present,
otherwise bootstraps from the known-good master source, then registers the
Rust worker adapter at POST /internal/generate.
"""
from __future__ import annotations

import importlib.util
import urllib.request
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_LOCAL_CANDIDATES = [
    _HERE / "generation_runtime_full.py",
    _HERE / "_main_impl.py",
]


def _load_module_from_path(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _load_impl():
    for candidate in _LOCAL_CANDIDATES:
        if candidate.exists() and candidate.stat().st_size > 1000:
            return _load_module_from_path("ava_generation_impl", candidate)

    # Bootstrap from master so this experimental branch never ships a broken service.
    url = (
        "https://raw.githubusercontent.com/Kian-kianmehr/Ava/master/"
        "backend/services/generation-service/app/main.py"
    )
    source = urllib.request.urlopen(url, timeout=30).read().decode("utf-8")
    path = _HERE / "_bootstrapped_main_impl.py"
    path.write_text(source, encoding="utf-8")
    return _load_module_from_path("ava_generation_impl", path)


_mod = _load_impl()
app = _mod.app

try:
    adapter_path = _HERE / "internal_adapter.py"
    if adapter_path.exists():
        _adapter = _load_module_from_path("ava_internal_adapter", adapter_path)
        _adapter.register_internal_routes(
            app,
            script_provider=_mod.script_provider,
            audio_provider=_mod.audio_provider,
            audio_dir=_mod.AUDIO_DIR,
        )
except Exception as _adapter_err:  # noqa: BLE001
    print("internal adapter not registered:", _adapter_err)
