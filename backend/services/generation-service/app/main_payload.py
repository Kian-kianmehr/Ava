# auto-generated: combines part files
from pathlib import Path
import importlib.util

def _load_part(name):
    p = Path(__file__).with_name(name)
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

_a = _load_part("main_payload_a.py")
_b = _load_part("main_payload_b.py")
PAYLOAD = _a.PART_A + _b.PART_B
