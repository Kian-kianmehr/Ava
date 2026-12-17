"""AVA Generation Service — zlib-embedded v1.9.12."""
from __future__ import annotations
import base64, zlib, types, sys
from pathlib import Path
_SRC = zlib.decompress(base64.b64decode(""""))
_m = types.ModuleType("_ava_gen")
_m.__file__ = str(Path(__file__).resolve())
_m.__name__ = "app.main"
sys.modules["app.main"] = _m
exec(compile(_SRC, str(Path(__file__).resolve()), "exec"), _m.__dict__)
app = _m.app
