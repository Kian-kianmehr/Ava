# auto-generated payload assembler
from pathlib import Path
import importlib.util

def _load(name):
    p = Path(__file__).with_name(name)
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def _get(mod, attr):
    return getattr(mod, attr)

parts = []
for i in range(3):
    m = _load(f"main_pa_{i}.py")
    parts.append(_get(m, f"C{i}"))
for i in range(3):
    m = _load(f"main_pb_{i}.py")
    parts.append(_get(m, f"D{i}"))
PAYLOAD = "".join(parts)
