"""AVA local_script — zlib-embedded Answer-First engine (v2)."""
from __future__ import annotations
import base64, zlib, types, sys
from pathlib import Path
_SRC = zlib.decompress(base64.b64decode("""PLACEHOLDER""")).decode()
_m = types.ModuleType("_ava_local_script")
_m.__file__ = str(Path(__file__).resolve())
_m.__name__ = "app.local_script"
sys.modules["app.local_script"] = _m
exec(compile(_SRC, str(Path(__file__).resolve()), "exec"), _m.__dict__)
local_persian_script = _m.local_persian_script
detect_repetition = _m.detect_repetition
