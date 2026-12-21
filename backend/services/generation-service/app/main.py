"""AVA Generation Service — part-file zlib boot v1.9.13."""
from __future__ import annotations
import base64, zlib, types, sys
from pathlib import Path
_dir = Path(__file__).resolve().parent
_parts = []
for i in range(10):
    p = _dir / f"main.z64.part{i}"
    if not p.exists():
        break
    _parts.append(p.read_text().strip())
if not _parts:
    raise RuntimeError("missing main.z64.part* embed files")
_SRC = zlib.decompress(base64.b64decode("".join(_parts)))
_m = types.ModuleType("_ava_gen")
_m.__file__ = str(Path(__file__).resolve())
_m.__name__ = "app.main"
sys.modules["app.main"] = _m
exec(compile(_SRC, str(Path(__file__).resolve()), "exec"), _m.__dict__)
app = _m.app
