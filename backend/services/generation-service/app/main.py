"""AVA Generation Service v1.9.5 (zlib-embedded)."""
import base64, zlib, types
_SRC = zlib.decompress(base64.b64decode("""
xœí=ksÛ¶ò»ÏÎÉÎ¤¤ä¸i¦i¦i¦
""")).decode()
_m = types.ModuleType("_ava_gen")
exec(compile(_SRC, "main_v195.py", "exec"), _m.__dict__)
app = _m.app
