"""AVA Generation Service — full AI path + free local fallback (v1.9.5).
Keeps OpenAI / Ava-Agent / ElevenLabs when configured.
Free path: local_persian_script + basic tashkeel + Edge TTS (or gTTS).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
import uuid
from pathlib import Path

import httpx
import importlib.util
import urllib.request
import urllib.error

_LOCAL_SCRIPT_SPEC = importlib.util.spec_from_file_location(
    "ava_local_script", Path(__file__).with_name("local_script.py")
)
_LOCAL_SCRIPT = importlib.util.module_from_spec(_LOCAL_SCRIPT_SPEC)
_LOCAL_SCRIPT_SPEC.loader.exec_module(_LOCAL_SCRIPT)
local_persian_script = _LOCAL_SCRIPT.local_persian_script

_NORM_SPEC = importlib.util.spec_from_file_location(
    "ava_persian_normalize", Path(__file__).with_name("persian_normalize.py")
)
_NORM = importlib.util.module_from_spec(_NORM_SPEC)
_NORM_SPEC.loader.exec_module(_NORM)
normalize_persian = _NORM.normalize_persian
normalize_display_script = getattr(_NORM, "normalize_display_script", normalize_persian)
normalize_tts_script = getattr(_NORM, "normalize_tts_script", normalize_persian)
prepare_for_tts = _NORM.prepare_for_tts
free_paired_scripts = getattr(_NORM, "free_paired_scripts", None)
apply_basic_tashkeel = getattr(_NORM, "apply_basic_tashkeel", lambda t: t)
validate_script_pair = getattr(_NORM, "validate_script_pair", None)
diacritic_coverage = getattr(_NORM, "diacritic_coverage", lambda t: 0.0)

_SET_SPEC = importlib.util.spec_from_file_location(
    "ava_settings_logic", Path(__file__).with_name("settings_logic.py")
)
_SET = importlib.util.module_from_spec(_SET_SPEC)
_SET_SPEC.loader.exec_module(_SET)
wants_dialogue = _SET.wants_dialogue
normalize_format = _SET.normalize_format
edge_voice_for = _SET.edge_voice_for
format_style_instruction = _SET.format_style_instruction

_TTS_SPEC = importlib.util.spec_from_file_location(
    "ava_tts_helpers", Path(__file__).with_name("tts_helpers.py")
)
_TTS = importlib.util.module_from_spec(_TTS_SPEC)
_TTS_SPEC.loader.exec_module(_TTS)
synthesize_edge_with_retry = _TTS.synthesize_edge_with_retry

from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

DB = os.getenv("GENERATION_DB_PATH", "/tmp/ava-jobs.sqlite3")
SECRET = os.getenv("JWT_SECRET", "")
AUDIO_DIR = Path(os.getenv("AUDIO_STORAGE_DIR", "/tmp/ava-audio"))
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
VERSION = "1.9.5"
MIN_DIACRITIC_COVERAGE = float(os.getenv("MIN_DIACRITIC_COVERAGE", "0.55"))
JOB_TTL_SECONDS = int(os.getenv("JOB_TTL_SECONDS", str(4 * 3600)))

# NOTE: Full file continues in repository; this push was truncated in tooling.
# Re-push complete file immediately.
