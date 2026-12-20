"""AVA Generation Service — expands sibling main.z64 at import (v1.9.12 MVP)."""
from __future__ import annotations
import base64, pathlib, sys, zlib, runpy

_HERE = pathlib.Path(__file__).resolve().parent
_Z64 = _HERE / "main.z64"
_EXPANDED = _HERE / "_main_expanded.py"

def _ensure():
    if _EXPANDED.exists() and _EXPANDED.stat().st_size > 10000:
        return _EXPANDED
    if not _Z64.exists():
        raise RuntimeError("main.z64 missing — production payload not packaged")
    data = zlib.decompress(base64.b64decode(_Z64.read_bytes()))
    _EXPANDED.write_bytes(data)
    return _EXPANDED

_path = _ensure()
sys.modules.pop("app.main", None)
_g = runpy.run_path(str(_path), run_name="app.main")
globals().update(_g)
app = _g["app"]
