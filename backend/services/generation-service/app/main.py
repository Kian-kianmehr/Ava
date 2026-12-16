"""Thin entrypoint — loads generation_runtime and registers experimental adapter."""
from __future__ import annotations
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "generation_runtime", Path(__file__).with_name("generation_runtime.py")
)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

# Re-export app for uvicorn/gunicorn module path app.main:app
app = _mod.app

# Experimental Rust adapter (optional)
try:
    _aspec = importlib.util.spec_from_file_location(
        "ava_internal_adapter", Path(__file__).with_name("internal_adapter.py")
    )
    _amod = importlib.util.module_from_spec(_aspec)
    _aspec.loader.exec_module(_amod)
    _amod.register_internal_routes(
        app,
        script_provider=_mod.script_provider,
        audio_provider=_mod.audio_provider,
        audio_dir=_mod.AUDIO_DIR,
    )
except Exception as _adapter_err:
    print("internal adapter not registered:", _adapter_err)
