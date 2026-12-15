"""AVA Generation Service — full AI path + free local fallback (v1.9.4).
Keeps OpenAI / Ava-Agent / ElevenLabs when configured.
Free path: local_persian_script + basic tashkeel + Edge TTS (or gTTS).
Temporary generation only: jobs and audio expire via JOB_TTL_SECONDS.
"""
from __future__ import annotations

import asyncio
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
VERSION = "1.9.4"
MIN_DIACRITIC_COVERAGE = float(os.getenv("MIN_DIACRITIC_COVERAGE", "0.55"))
JOB_TTL_SECONDS = int(os.getenv("JOB_TTL_SECONDS", str(4 * 3600)))


def user_id(auth: str) -> str:
    return auth_service_user_id(auth)


def auth_service_user_id(auth: str) -> str:
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "توکن ورود ارسال نشده است")
    auth_url = os.getenv("AUTH_SERVICE_URL", "https://ava-auth-service-4vux.onrender.com").rstrip("/")
    request = urllib.request.Request(
        auth_url + "/me",
        headers={"Authorization": auth, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not isinstance(result, dict) or not result.get("id"):
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
        return str(result["id"])
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
        raise HTTPException(503, "سرویس احراز هویت موقتاً در دسترس نیست")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        raise HTTPException(503, "ارتباط با سرویس احراز هویت برقرار نشد")


def db():
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute(
        "CREATE TABLE IF NOT EXISTS jobs("
        "id TEXT PRIMARY KEY,status TEXT,progress INTEGER,message TEXT,"
        "request TEXT,podcast_id TEXT,script TEXT,audio_file TEXT,error TEXT,"
        "created_at INTEGER,updated_at INTEGER,user_id TEXT)"
    )
    cols = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
    if "user_id" not in cols:
        c.execute("ALTER TABLE jobs ADD COLUMN user_id TEXT")
    if "display_script" not in cols:
        c.execute("ALTER TABLE jobs ADD COLUMN display_script TEXT")
    if "tts_script" not in cols:
        c.execute("ALTER TABLE jobs ADD COLUMN tts_script TEXT")
    return c


def cleanup_expired_jobs() -> int:
    """Delete job rows and audio files older than JOB_TTL_SECONDS. Active jobs are kept."""
    cutoff = int(time.time()) - JOB_TTL_SECONDS
    removed = 0
    with db() as conn:
        rows = conn.execute(
            "SELECT id, audio_file, status FROM jobs WHERE updated_at < ? AND status NOT IN (?, ?)",
            (cutoff, "queued", "processing"),
        ).fetchall()
        for row in rows:
            path = row["audio_file"]
            if path:
                try:
                    p = Path(path)
                    if p.exists():
                        p.unlink()
                except OSError:
                    pass
            conn.execute("DELETE FROM jobs WHERE id=?", (row["id"],))
            removed += 1
        try:
            for mp3 in AUDIO_DIR.glob("*.mp3"):
                try:
                    if mp3.stat().st_mtime < cutoff:
                        mp3.unlink()
                except OSError:
                    pass
        except OSError:
            pass
    return removed


class JobRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=1000)
    duration_minutes: int = Field(ge=20, le=60)
    format: str = "مستند"
    tone: str = "هوشمند و خودمانی"
    audience: str = "علاقه‌مندان کنجکاو"
    speakers: int = Field(default=1, ge=1, le=3)
    voice_id: str = "fa-default"
    sources: list[str] = []
    podcast_id: str | None = None


def _build_free_paired(display: str) -> tuple[str, str]:
    if free_paired_scripts:
        pair = free_paired_scripts(display)
        return pair["display_script"], pair["tts_script"]
    display_n = normalize_display_script(display)
    tts_n = normalize_tts_script(apply_basic_tashkeel(display_n))
    return display_n, tts_n


def validate_generated_script(script: str, duration_minutes: int) -> list[str]:
    problems: list[str] = []
    text = (script or "").strip()
    words = re.findall(r"[\w\u200c]+", text, flags=re.UNICODE)
    minimum_words = max(1200, duration_minutes * 60)
    if len(words) < minimum_words:
        problems.append(f"script too short: {len(words)} words; expected at least {minimum_words}")
    sentences = [re.sub(r"[\s،؛,.!?؟:]+", " ", x).strip().lower() for x in re.split(r"(?<=[.!?؟])\s+|\n+", text) if len(x.strip()) > 35]
    counts: dict[str, int] = {}
    for sentence in sentences:
        counts[sentence] = counts.get(sentence, 0) + 1
    if any(count >= 3 for count in counts.values()):
        problems.append("repeated sentences detected")
    filler = ("در بخش ", "نکته کلیدی در ", "برای این بخش، یک مثال کافی نیست", "از زاویه این بخش حرف می‌زنیم تا از تکرار کلی‌گویی فاصله بگیریم")
    if sum(text.count(phrase) for phrase in filler) >= 3:
        problems.append("template-style filler detected")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 180]
    normalized = [re.sub(r"[\W_]+", "", p.lower())[:240] for p in paragraphs]
    if len(normalized) != len(set(normalized)):
        problems.append("duplicate paragraphs detected")
    return problems
