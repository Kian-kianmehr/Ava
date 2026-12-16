"""AVA Generation Service v1.9.5 — chunk-assembled runtime."""
from pathlib import Path
import base64, zlib, types, sys
here = Path(__file__).resolve().parent
parts = []
for p in sorted(here.glob("_chunk_*.txt")):
    parts.append(p.read_text())
_SRC = zlib.decompress(base64.b64decode("".join(parts))).decode()
_m = types.ModuleType("_ava_gen")
_m.__file__ = str(Path(__file__).resolve())
_m.__name__ = "app.main"
sys.modules["app.main"] = _m
exec(compile(_SRC, str(Path(__file__).resolve()), "exec"), _m.__dict__)
app = _m.app
