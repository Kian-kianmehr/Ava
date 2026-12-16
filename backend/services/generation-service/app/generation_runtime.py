"""Assemble generation_runtime from part files (experimental branch packaging)."""
from pathlib import Path
_a = Path(__file__).with_name("generation_runtime_a.py").read_text(encoding="utf-8")
_b = Path(__file__).with_name("generation_runtime_b.py").read_text(encoding="utf-8")
exec(compile(_a + _b, str(Path(__file__).with_name("generation_runtime.py")), "exec"), globals())
