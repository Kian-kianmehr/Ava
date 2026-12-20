"""AVA Generation Service — expands main.z64 parts at import (v1.9.12 MVP)."""
from __future__ import annotations
import base64, pathlib, sys, zlib, runpy

_HERE = pathlib.Path(__file__).resolve().parent
_EXPANDED = _HERE / "_main_expanded.py"

def _payload() -> bytes:
    single = _HERE / "main.z64"
    if single.exists() and single.stat().st_size > 1000:
        return single.read_bytes()
    parts = []
    for i in range(8):
        p = _HERE / f"main.z64.part{i}"
        if not p.exists():
            break
        parts.append(p.read_text(encoding="ascii"))
    if not parts:
        raise RuntimeError("main.z64 payload missing")
    return "".join(parts).encode("ascii")

def _ensure():
    if _EXPANDED.exists() and _EXPANDED.stat().st_size > 10000:
        return _EXPANDED
    data = zlib.decompress(base64.b64decode(_payload()))
    _EXPANDED.write_bytes(data)
    return _EXPANDED

_path = _ensure()
sys.modules.pop("app.main", None)
_g = runpy.run_path(str(_path), run_name="app.main")
globals().update(_g)
app = _g["app"]
