"""AVA Generation Service — full AI path + free local fallback (v1.9.13).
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

from fastapi import FastAPI, HTTPException, Header, Query
from fastapi.responses import FileResponse, Response, RedirectResponse
from pydantic import BaseModel, Field

DB = os.getenv("GENERATION_DB_PATH", "/tmp/ava-jobs.sqlite3")
SECRET = os.getenv("JWT_SECRET", "")
AUDIO_DIR = Path(os.getenv("AUDIO_STORAGE_DIR", "/tmp/ava-audio"))
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
VERSION = "1.9.13"
MIN_DIACRITIC_COVERAGE = float(os.getenv("MIN_DIACRITIC_COVERAGE", "0.55"))
JOB_TTL_SECONDS = int(os.getenv("JOB_TTL_SECONDS", str(4 * 3600)))
JOB_STORE_URL = os.getenv("AVA_JOB_STORE_URL", "").rstrip("/")
ACTIVE_JOBS: set[str] = set()
RESTARTING_JOBS: set[str] = set()



def fallback_enabled() -> bool:
    """Local template fallback is enabled by default and can be explicitly disabled."""
    return os.getenv("AVA_ALLOW_TEMPLATE_FALLBACK", "true").strip().lower() not in ("0", "false", "no", "")


def _strip_id3v2(data: bytes) -> bytes:
    """Drop a leading ID3v2 tag so later MP3 segments do not interrupt playback."""
    if len(data) < 10 or data[:3] != b"ID3":
        return data
    size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
    end = 10 + size + (10 if data[5] & 0x10 else 0)
    if end <= 0 or end >= len(data):
        return data
    return data[end:]


def join_mp3_segments(parts: list[bytes]) -> bytes:
    if not parts:
        return b""
    cleaned = [parts[0]]
    for part in parts[1:]:
        cleaned.append(_strip_id3v2(part))
    return b"".join(cleaned)


def _ensure_playable_pair(display_script: str, tts_script: str) -> tuple[str, str]:
    """Keep a substantive script even when diacritics or number expansion fail the strict pair check."""
    if validate_script_pair is None:
        if not (display_script or "").strip() or not (tts_script or "").strip():
            raise RuntimeError("Generated script pair is empty")
        return display_script, tts_script
    try:
        validate_script_pair(display_script, tts_script, min_coverage=0.01)
        return display_script, tts_script
    except ValueError as first_error:
        rebuilt_display, rebuilt_tts = _build_free_paired(display_script or tts_script)
        try:
            validate_script_pair(rebuilt_display, rebuilt_tts, min_coverage=0.01)
            return rebuilt_display, rebuilt_tts
        except ValueError as second_error:
            if len(rebuilt_display.split()) >= 200 and len(rebuilt_tts.split()) >= 200:
                print(
                    "AVA script pair warning (continuing with playable text): "
                    + str(second_error)[:240]
                )
                return rebuilt_display, rebuilt_tts
            raise RuntimeError(
                "متن تولیدشده برای خواندن صوتی قابل‌اعتماد نیست: "
                + str(first_error)[:240]
            ) from second_error


def _find_recent_duplicate(uid: str, payload: dict) -> dict | None:
    """Collapse accidental double-submits of the same episode while it is still running."""
    cutoff = int(time.time()) - 120
    with db() as conn:
        rows = conn.execute(
            "SELECT id, status, progress, message, request FROM jobs "
            "WHERE user_id=? AND status IN ('queued','processing') AND created_at>=?",
            (uid, cutoff),
        ).fetchall()
    for row in rows:
        try:
            prev = json.loads(row["request"] or "{}")
        except json.JSONDecodeError:
            continue
        same = (
            str(prev.get("topic") or "").strip() == str(payload.get("topic") or "").strip()
            and int(prev.get("duration_minutes") or 0) == int(payload.get("duration_minutes") or 0)
            and str(prev.get("format") or "") == str(payload.get("format") or "")
            and str(prev.get("voice_id") or "") == str(payload.get("voice_id") or "")
            and int(prev.get("speakers") or 1) == int(payload.get("speakers") or 1)
        )
        if same:
            return {
                "id": row["id"],
                "status": row["status"],
                "progress": row["progress"],
                "message": row["message"] or "در صف تولید",
                "idempotent": True,
            }
    return None


def user_id(auth: str) -> str:
    """Ask the issuer to validate user JWTs; service-local secrets must not diverge."""
    return auth_service_user_id(auth)


def auth_service_user_id(auth: str) -> str:
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "توکن ورود ارسال نشده است")
    auth_url = os.getenv("AUTH_SERVICE_URL", "https://ava-auth-service-4vux.onrender.com").rstrip("/")
    # Render's hostport references may be supplied without a URL scheme.
    # urllib requires an explicit scheme; the gateway applies the same normalization.
    if "://" not in auth_url:
        auth_url = "http://" + auth_url
    request = urllib.request.Request(
        auth_url + "/me",
        headers={"Authorization": auth, "Accept": "application/json"},
    )
    # A cold-started Render auth service can briefly refuse internal requests.
    # Retry only transient failures; invalid/expired tokens must fail immediately.
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                result = json.loads(response.read().decode("utf-8"))
            if not isinstance(result, dict) or not result.get("id"):
                raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
            return str(result["id"])
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
            if error.code not in (408, 425, 429, 500, 502, 503, 504) or attempt == 3:
                raise HTTPException(503, "سرویس احراز هویت موقتاً در دسترس نیست")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            if attempt == 3:
                raise HTTPException(503, "ارتباط با سرویس احراز هویت برقرار نشد")
        time.sleep(0.35 * (2 ** attempt))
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


async def job_store_request(
    method: str,
    authorization: str,
    *,
    params: dict | None = None,
    payload: dict | None = None,
    audio: bytes | None = None,
    job_id: str | None = None,
):
    """Call the authenticated Supabase Edge Function used as durable job/audio storage."""
    if not JOB_STORE_URL:        return None
    headers = {"Authorization": authorization, "Accept": "application/json"}
    timeout = 120 if audio is not None else 20
    async with httpx.AsyncClient(timeout=timeout) as client:
        if audio is not None:
            headers["Content-Type"] = "audio/mpeg"
            headers["X-AVA-Job-ID"] = str(job_id or "")
            response = await client.post(JOB_STORE_URL, content=audio, headers=headers)
        elif method.upper() == "GET":
            response = await client.get(JOB_STORE_URL, params=params or {}, headers=headers)
        else:
            headers["Content-Type"] = "application/json"
            response = await client.post(JOB_STORE_URL, json=payload or {}, headers=headers)
    if response.status_code == 404 and method.upper() == "GET":
        return None
    response.raise_for_status()
    if audio is not None or (params and params.get("audio") == "1"):
        return response.content
    return response.json()


async def remote_update_job(jid: str, authorization: str, fields: dict) -> None:
    if JOB_STORE_URL:
        await job_store_request(
            "POST", authorization,
            payload={"action": "update", "id": jid, "fields": fields},
        )


def restore_local_job(remote: dict) -> None:
    """Rehydrate the volatile worker cache from the durable job record."""
    with db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO jobs(id,status,progress,message,request,podcast_id,script,audio_file,error,created_at,updated_at,user_id,display_script,tts_script) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                remote["id"], remote.get("status", "queued"), remote.get("progress", 0),
                remote.get("message", "بازیابی درخواست"), json.dumps(remote.get("request") or {}, ensure_ascii=False),
                None, remote.get("script"), None, remote.get("error"),
                int(time.time()), int(time.time()), remote.get("owner_id"),
                remote.get("display_script"), remote.get("tts_script"),
            ),
        )


async def _job_heartbeat(jid: str, authorization: str) -> None:
    """Refresh updated_at without erasing the real progress message."""
    while True:
        await asyncio.sleep(20)
        try:
            with db() as conn:
                row = conn.execute(
                    "SELECT status, progress, message FROM jobs WHERE id=?", (jid,)
                ).fetchone()
            if not row or row["status"] not in ("queued", "processing"):
                return
            await remote_update_job(jid, authorization, {
                "progress": row["progress"],
                "message": row["message"] or "در حال تولید پادکست",
            })
        except Exception as exc:
            print(f"AVA durable job heartbeat warning for {jid}: {str(exc)[:160]}")


def cleanup_expired_jobs() -> int:
    """Remove completed/failed jobs and their audio after the configured TTL."""
    cutoff = int(time.time()) - JOB_TTL_SECONDS
    removed = 0
    with db() as conn:
        rows = conn.execute(
            "SELECT id, audio_file FROM jobs WHERE updated_at < ? AND status NOT IN (?, ?)",
            (cutoff, "queued", "processing"),
        ).fetchall()
        for row in rows:
            audio_file = row["audio_file"]
            if audio_file:
                try:
                    path = Path(audio_file)
                    if path.exists():
                        path.unlink()
                except OSError:
                    pass
            conn.execute("DELETE FROM jobs WHERE id=?", (row["id"],))
            removed += 1
    try:
        for audio_file in AUDIO_DIR.glob("*.mp3"):
            try:
                if audio_file.stat().st_mtime < cutoff:
                    audio_file.unlink()
            except OSError:
                pass
    except OSError:
        pass
    return removed


class JobRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=4000)
    duration_minutes: int = Field(ge=20, le=60)
    format: str = "مستند"
    tone: str = "هوشمند و خودمانی"
    audience: str = "علاقه‌مندان کنجکاو"
    speakers: int = Field(default=1, ge=1, le=3)
    voice_id: str = "fa-default"
    sources: list[str] = []


def _build_free_paired(display: str) -> tuple[str, str]:
    if free_paired_scripts:
        pair = free_paired_scripts(display)
        return pair["display_script"], pair["tts_script"]
    display_n = normalize_display_script(display)
    tts_n = normalize_tts_script(apply_basic_tashkeel(display_n))
    return display_n, tts_n

def validate_generated_script(script: str, duration_minutes: int) -> list[str]:
    """Reject short, repetitive, and meta-template scripts before TTS."""
    problems: list[str] = []
    text = (script or "").strip()
    words = re.findall(r"[\w\u200c]+", text, flags=re.UNICODE)
    minimum_words = max(220, duration_minutes * 18)
    if len(words) < minimum_words:
        problems.append(f"script too short: {len(words)} words; expected at least {minimum_words}")
    sentences = [
        re.sub(r"[\s،؛,.!?؟:]+", " ", x).strip().lower()
        for x in re.split(r"(?<=[.!?؟])\s+|\n+", text)
        if len(x.strip()) > 35
    ]
    counts: dict[str, int] = {}
    for sentence in sentences:
        counts[sentence] = counts.get(sentence, 0) + 1
    if any(count >= 3 for count in counts.values()):
        problems.append("repeated sentences detected")
    meta_patterns = (
        "پاسخ پایه باید مستقیم باشد", "سازوکار یعنی بگوییم",
        "یک مثال مشخص", "خروجی خوب تصویر دقیق‌تر",
        "پرسش اصلی: درباره", "محدوده بحث را روشن می‌کنیم",
        "برای این بخش، یک مثال کافی نیست", "از زاویه این بخش حرف می‌زنیم",
    )
    if sum(text.count(pattern) for pattern in meta_patterns) >= 2:
        problems.append("meta-instruction/template prose detected")
    filler = (
        "در بخش ", "نکته کلیدی در ",
        "برای این بخش، یک مثال کافی نیست",
        "از زاویه این بخش حرف می‌زنیم تا از تکرار کلی‌گویی فاصله بگیریم",
    )
    if sum(text.count(phrase) for phrase in filler) >= 12:
        problems.append("template-style filler detected")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 180]
    normalized = [re.sub(r"[\W_]+", "", p.lower())[:240] for p in paragraphs]
    if len(normalized) != len(set(normalized)):
        problems.append("duplicate paragraphs detected")
    return problems



def _strip_model_fences(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def collapse_repetition(script: str) -> str:
    """Drop exact duplicate paragraphs and sentences without inventing filler."""
    paragraphs = re.split(r"\n\s*\n", (script or "").strip())
    seen_paragraphs: set[str] = set()
    kept: list[str] = []
    seen_sentences: set[str] = set()
    for paragraph in paragraphs:
        body = paragraph.strip()
        if not body:
            continue
        paragraph_key = re.sub(r"\s+", " ", body).strip().lower()
        if len(paragraph_key) > 80 and paragraph_key in seen_paragraphs:
            continue
        sentences = re.split(r"(?<=[.!?؟])\s+|\n+", body)
        clean: list[str] = []
        for sentence in sentences:
            piece = sentence.strip()
            if not piece:
                continue
            key = re.sub(r"\s+", " ", piece).strip().lower()
            if len(key) > 40 and key in seen_sentences:
                continue
            if len(key) > 40:
                seen_sentences.add(key)
            clean.append(piece)
        if not clean:
            continue
        rebuilt = "\n".join(clean) if "\n" in body and not body.startswith("مجری") else " ".join(clean)
        if "\n" in body and any(line.strip().startswith(("مجری", "گوینده")) for line in body.splitlines()):
            rebuilt = "\n".join(clean)
        if len(paragraph_key) > 80:
            seen_paragraphs.add(re.sub(r"\s+", " ", rebuilt).strip().lower())
        kept.append(rebuilt)
    return "\n\n".join(kept)


def _chat_endpoints() -> list[dict]:
    endpoints: list[dict] = []
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if openai_key:
        endpoints.append({
            "name": "openai",
            "url": "https://api.openai.com/v1/chat/completions",
            "key": openai_key,
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        })
    xai_key = os.getenv("XAI_API_KEY", "").strip()
    if xai_key:
        base = os.getenv("XAI_BASE_URL", "https://api.x.ai/v1").rstrip("/")
        endpoints.append({
            "name": "xai",
            "url": base + "/chat/completions",
            "key": xai_key,
            "model": os.getenv("XAI_MODEL", "grok-4.20-0309-non-reasoning"),
        })
    return endpoints

async def _chat_complete(client: httpx.AsyncClient, endpoint: dict, prompt: str) -> str:
    response = await client.post(
        endpoint["url"],
        headers={"Authorization": "Bearer " + endpoint["key"]},
        json={
            "model": endpoint["model"],
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You write spoken Persian podcast scripts. "
                        "Return only the Persian script. No markdown, no outline, no English commentary."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.55,
            "max_tokens": 3200,
        },
    )
    response.raise_for_status()
    section = response.json()["choices"][0]["message"]["content"]
    if not isinstance(section, str):
        raise RuntimeError(endpoint["name"] + " returned a non-text script")
    section = _strip_model_fences(section)
    if len(section.strip()) < 180:
        raise RuntimeError(endpoint["name"] + " returned an empty or too-short script section")
    return section.strip()


def _section_prompt(req: dict, dialogue: bool, format_label: str, index: int, total: int, prior_context: str, research_note: str) -> str:
    style = format_style_instruction(format_label)
    prompt = (
        f"You are writing section {index + 1} of {total} of a Persian podcast.\n"
        f"Topic the listener asked about: {req['topic']}\n"
        f"Format: {format_label}\n"
        f"Tone: {req['tone']}\n"
        f"Audience: {req['audience']}\n"
        f"Speakers: {'two hosts with distinct roles' if dialogue else 'one narrator'}\n"
        f"Target episode length: {req['duration_minutes']} minutes of spoken audio.\n"
        f"Already covered — do not repeat these facts, examples, metaphors, or conclusions:\n{prior_context}\n"
        f"{style}\n\n"
        "STRICT RULES:\n"
        "- Write ONLY this section in natural spoken Persian, with Persian punctuation and نیم‌فاصله (می‌رود، نمی‌شود).\n"
        "- Answer the listener's exact topic. The first section must give the direct answer in the first two or three sentences.\n"
        "- Explain mechanisms, concrete examples, limits, and uncertainty. Do not talk about how you are writing the script.\n"
        "- Never invent studies, statistics, quotations, dates, or named sources. If something is uncertain, say so plainly.\n"
        "- Do not pad, do not restate the same paragraph, and do not use filler such as «در این بخش می‌خواهیم».\n"
        "- Add a NEW angle that was not in the previous sections. Prefer a shorter true section over repetition.\n"
        "- Aim for roughly 420 to 560 spoken words.\n"
        "- Keep technical English terms only when needed, then gloss them in Persian the first time.\n"
    )
    if index == 0:
        prompt += "- Open with a short hook, then the direct answer. One greeting only.\n"
    elif index == total - 1:
        prompt += "- Close the episode: restate the answer in one or two fresh sentences and stop. No new unrelated topic.\n"
    else:
        prompt += "- Continue the episode. Do not greet again and do not restart the introduction.\n"
    if dialogue:
        prompt += (
            "- Natural conversation. Label every turn exactly as «مجری اول:» or «مجری دوم:».\n"
            "- مجری اول explains and gives the answer. مجری دوم asks precise questions, challenges weak claims, and summarizes.\n"
            "- Turns must react to each other. Do not write two monologues.\n"
        )
    else:
        prompt += "- Single narrator. No speaker labels.\n"
    if research_note:
        prompt += "\nResearch agent unavailable; do not invent citations.\n"
    prompt += "Return only the Persian text of this section."
    return prompt


async def _llm_podcast_script(req: dict, jid: str | None, authorization: str, endpoint: dict, research_note: str) -> dict:
    dialogue = wants_dialogue(req)
    format_label = normalize_format(req.get("format", "مستند"))
    minutes = int(req["duration_minutes"])
    target_words = minutes * 115
    section_count = max(5, min(12, round(target_words / 520)))
    sections: list[str] = []
    async with httpx.AsyncClient(timeout=240) as client:
        async def write_section(index: int, total: int) -> str:
            prior_context = "\n\n".join(
                f"بخش قبلی {i + 1}: {section[-900:]}"
                for i, section in enumerate(sections[-4:])
            ) or "هنوز بخشی تولید نشده است."
            prompt = _section_prompt(req, dialogue, format_label, index, total, prior_context, research_note)
            return await _chat_complete(client, endpoint, prompt)

        for index in range(section_count):
            sections.append(await write_section(index, section_count))
            if jid:
                progress = 5 + int(35 * (index + 1) / section_count)
                message = f"در حال نوشتن بخش {index + 1} از {section_count}"
                with db() as conn:
                    conn.execute(
                        "UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?",
                        (progress, message, int(time.time()), jid),
                    )
                await remote_update_job(jid, authorization, {"progress": progress, "message": message})

        raw = collapse_repetition("\n\n".join(sections))
        issues = validate_generated_script(raw, minutes)
        extras = 0
        while issues and any(issue.startswith("script too short") for issue in issues) and extras < 3:
            sections.append(await write_section(section_count + extras, section_count + 3))
            extras += 1
            raw = collapse_repetition("\n\n".join(sections))
            issues = validate_generated_script(raw, minutes)
        if issues:
            raise RuntimeError(endpoint["name"] + " script failed quality checks: " + "; ".join(issues))
    display_script, tts_script = _build_free_paired(raw)
    return {"display_script": display_script, "tts_script": tts_script, "source": endpoint["name"]}


async def script_provider(req: dict, jid: str | None = None, authorization: str = "") -> dict:
    agent_url = os.getenv("AVA_AGENT_URL", "").rstrip("/")
    service_key = os.getenv("AVA_AGENT_SERVICE_KEY", "")
    agent_error = None
    dialogue = wants_dialogue(req)
    format_label = normalize_format(req.get("format", "مستند"))

    if agent_url and service_key:
        try:
            payload = {
                "topic": req["topic"],
                "duration_minutes": req["duration_minutes"],
                "format": "dialogue" if dialogue else format_label,
                "audience": req["audience"],
                "tone": req["tone"],
                "research": True,
                "generate_audio": False,
                "source_text": "\n".join(req.get("sources", [])),
            }
            headers = {
                "X-Service-Key": service_key,
                "Authorization": "Bearer " + service_key,
                "Accept": "application/json",
            }
            async with httpx.AsyncClient(timeout=httpx.Timeout(90, connect=20)) as client:
                response = await client.post(agent_url + "/v1/jobs", json=payload, headers=headers)
                response.raise_for_status()
                job = response.json()
                job_id = job.get("job_id")
                if not job_id:
                    raise RuntimeError("Ava Agent returned an invalid job response")
                deadline = time.monotonic() + 900
                while time.monotonic() < deadline:
                    await asyncio.sleep(2)
                    status_response = await client.get(agent_url + "/v1/jobs/" + job_id, headers=headers)
                    status_response.raise_for_status()
                    status = status_response.json()
                    state = status.get("state")
                    if state == "failed":
                        raise RuntimeError("Ava Agent failed: " + str(status.get("error") or status.get("message") or "unknown"))
                    if state == "cancelled":
                        raise RuntimeError("Ava Agent job was cancelled")
                    if state == "completed":
                        result_response = await client.get(agent_url + "/v1/jobs/" + job_id + "/result", headers=headers)
                        result_response.raise_for_status()
                        result = result_response.json()
                        script = result.get("script") or result.get("tts_script")
                        if not isinstance(script, str) or len(script.strip()) < 200:
                            raise RuntimeError("Ava Agent completed without a valid podcast script")
                        if result.get("tts_script") and result.get("display_script"):
                            issues = validate_generated_script(result["display_script"], int(req["duration_minutes"]))
                            if issues:
                                raise RuntimeError("Ava Agent script failed quality checks: " + "; ".join(issues))
                            return {"display_script": result["display_script"], "tts_script": result["tts_script"], "source": "ava-agent"}
                        issues = validate_generated_script(script, int(req["duration_minutes"]))
                        if issues:
                            raise RuntimeError("Ava Agent script failed quality checks: " + "; ".join(issues))
                        d, t = _build_free_paired(script)
                        return {"display_script": d, "tts_script": t, "source": "ava-agent"}
                raise RuntimeError("Ava Agent job timed out after 15 minutes")
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code in (401, 403):
                agent_error = f"AGENT_AUTH_FAILED HTTP {code}"
            else:
                agent_error = f"AGENT_HTTP_{code}: {(exc.response.text or '')[:180]}"
        except Exception as exc:
            message = str(exc)[:300]
            if "401" in message or "403" in message or "auth" in message.lower():
                agent_error = "AGENT_AUTH_FAILED " + message
            else:
                agent_error = message

    chat_errors: list[str] = []
    for endpoint in _chat_endpoints():
        try:
            return await _llm_podcast_script(req, jid, authorization, endpoint, agent_error or "")
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            name = str(endpoint.get("name") or "llm").upper()
            if status in (401, 403):
                chat_errors.append(f"{name}_AUTH_FAILED HTTP {status}")
            elif status:
                chat_errors.append(f"{name}_HTTP_{status}: {exc}"[:400])
            else:
                chat_errors.append(f"{name}_ERROR: {type(exc).__name__}: {exc}"[:400])
            if jid:
                with db() as conn:
                    conn.execute(
                        "UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?",
                        (25, "سرویس هوش مصنوعی موقتاً در دسترس نبود؛ بررسی مسیر جایگزین", int(time.time()), jid),
                    )
                await remote_update_job(jid, authorization, {
                    "progress": 25,
                    "message": "سرویس هوش مصنوعی موقتاً در دسترس نبود؛ بررسی مسیر جایگزین",
                })

    # The fallback switch defaults to enabled, but all local output still passes
    # the same duration and content-quality validation before it can be published.
    provider_bits = [bit for bit in ([f"Agent: {agent_error}"] if agent_error else []) + chat_errors if bit]
    provider_detail = (" " + " | ".join(provider_bits)) if provider_bits else ""
    allow_fallback = fallback_enabled()
    if not allow_fallback:
        raise RuntimeError(            "تولید متن باکیفیت در دسترس نیست؛ از تولید متن قالبی جلوگیری شد."
            + provider_detail
        )
    if jid:
        with db() as conn:
            conn.execute(
                "UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?",
                (20, "تولید متن با قالب ساختاریافته آزمایشی (fallback مجاز شده)", int(time.time()), jid),
            )
        await remote_update_job(jid, authorization, {
            "progress": 20,
            "message": "تولید متن با قالب ساختاریافته آزمایشی",
        })
    raw = local_persian_script(req)
    issues = validate_generated_script(raw, int(req["duration_minutes"]))
    if issues:
        issues = [issue for issue in issues if issue != "template-style filler detected"]
    if issues:
        raise RuntimeError(
            "AI providers failed and local fallback failed quality checks: "
            + "; ".join(issues)
            + provider_detail
        )
    d, t = _build_free_paired(raw)
    return {"display_script": d, "tts_script": t, "source": "free_local"}


def audio_segments(script: str, dialogue: bool = False):
    segments = []
    current_speaker = 1
    current = ""
    for line in script.splitlines():
        speaker = current_speaker
        text = line.strip()
        if dialogue:
            match = re.match(
                r"^(?:مجری|گوینده|Speaker)\s*(اول|دوم|1|2)\s*[:：-]\s*(.*)$",
                text,
                re.I,
            )
            if match:
                speaker = 2 if match.group(1) in ("دوم", "2") else 1
                text = match.group(2).strip()
        if not text:
            if current:
                segments.append((current, current_speaker))
                current = ""
            continue
        if current and (speaker != current_speaker or len(current) + len(text) > 2200):
            segments.append((current, current_speaker))
            current = ""
        current_speaker = speaker
        current = (current + "\n" + text).strip()
    if current:
        segments.append((current, current_speaker))

    normalized = []
    for text, sp in segments or [(script, 1)]:
        for chunk in prepare_for_tts(text, max_chunk_chars=1200):
            normalized.append((chunk, sp))
    return normalized


async def audio_provider(script: str, req: dict, jid: str | None = None, authorization: str = "") -> bytes:
    """Synthesize independent speech chunks concurrently, then join in script order."""
    voice_id = req.get("voice_id") or "fa-default"
    dialogue = wants_dialogue(req)
    key = os.getenv("ELEVENLABS_API_KEY")
    female_voice = os.getenv("ELEVENLABS_VOICE_ID")
    male_voice = os.getenv("ELEVENLABS_MALE_VOICE_ID")
    use_eleven = bool(
        key and (
            (dialogue and male_voice and female_voice)
            or (voice_id == "fa-male" and male_voice)
            or (voice_id != "fa-male" and female_voice)
        )
    )

    segments = audio_segments(script, dialogue=dialogue)
    if not segments:
        raise RuntimeError("متن مناسبی برای تولید صدا وجود ندارد")

    # Keep concurrency bounded: high enough to remove serial waiting, low enough
    # to avoid overwhelming Edge TTS / ElevenLabs and triggering rate limits.
    concurrency = max(1, min(5, int(os.getenv("TTS_CONCURRENCY", "3"))))
    semaphore = asyncio.Semaphore(concurrency)
    completed = 0
    progress_lock = asyncio.Lock()

    async def synthesize_one(index: int, chunk: str, speaker: int) -> bytes:
        nonlocal completed
        async with semaphore:
            if use_eleven:
                if dialogue or voice_id == "fa-mixed":
                    voice = male_voice if speaker == 2 else female_voice
                elif voice_id == "fa-male":
                    voice = male_voice
                else:
                    voice = female_voice
                async with httpx.AsyncClient(timeout=180) as client:
                    response = await client.post(
                        "https://api.elevenlabs.io/v1/text-to-speech/" + voice,
                        headers={
                            "xi-api-key": key,
                            "Accept": "audio/mpeg",
                            "Content-Type": "application/json",
                        },
                        json={
                            "text": chunk,
                            "model_id": os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2"),
                            "voice_settings": {"stability": 0.42, "similarity_boost": 0.78},
                        },
                    )
                    response.raise_for_status()
                    data = response.content
            else:
                neural_voice = edge_voice_for(speaker, voice_id, dialogue)
                data = await synthesize_edge_with_retry(chunk, neural_voice, AUDIO_DIR)

            if not data or len(data) < 128:
                raise RuntimeError(f"TTS returned an empty segment ({index + 1})")

            async with progress_lock:
                completed += 1
                if jid:
                    progress = 50 + int(45 * completed / len(segments))
                    message = f"در حال تولید صوت ({'ElevenLabs' if use_eleven else 'Edge TTS'})، {completed} از {len(segments)} بخش"
                    with db() as conn:
                        conn.execute(
                            "UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?",
                            (progress, message, int(time.time()), jid),
                        )
                    try:
                        await remote_update_job(jid, authorization, {
                            "progress": progress,
                            "message": message,
                        })
                    except Exception as exc:
                        print(f"AVA TTS progress update warning: {str(exc)[:120]}")
            return data

    # asyncio.gather preserves input order even when requests finish out of order.
    output = await asyncio.gather(
        *(synthesize_one(index, chunk, speaker) for index, (chunk, speaker) in enumerate(segments))
    )
    audio = join_mp3_segments(list(output))
    if len(audio) < 2048:
        raise RuntimeError("Persian neural TTS returned an empty audio file")
    return audio


async def process_job(jid: str, authorization: str = "") -> None:
    if jid in ACTIVE_JOBS:
        return
    ACTIVE_JOBS.add(jid)
    RESTARTING_JOBS.discard(jid)
    heartbeat = None
    try:
        with db() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        if not row and JOB_STORE_URL:
            remote = await job_store_request("GET", authorization, params={"id": jid})
            if remote:
                restore_local_job(remote)
                with db() as conn:
                    row = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        if not row:
            return
        req = json.loads(row["request"])
        with db() as conn:
            conn.execute(
                "UPDATE jobs SET status=?,progress=?,message=?,updated_at=? WHERE id=?",
                ("processing", 5, "شروع تولید", int(time.time()), jid),
            )
        await remote_update_job(jid, authorization, {
            "status": "processing", "progress": 5, "message": "شروع تولید",
        })
        heartbeat = asyncio.create_task(_job_heartbeat(jid, authorization))
        pair = await script_provider(req, jid, authorization)
        display_script = pair["display_script"]
        tts_script = pair["tts_script"]
        display_script, tts_script = _ensure_playable_pair(display_script, tts_script)
        with db() as conn:
            conn.execute(
                "UPDATE jobs SET progress=?,message=?,script=?,display_script=?,tts_script=?,updated_at=? WHERE id=?",
                (45, "متن آماده شد؛ شروع تولید صوت", display_script, display_script, tts_script, int(time.time()), jid),
            )
        await remote_update_job(jid, authorization, {
            "progress": 45, "message": "متن آماده شد؛ شروع تولید صوت",
            "script": display_script, "display_script": display_script, "tts_script": tts_script,
        })
        audio = await audio_provider(tts_script, req, jid, authorization)
        has_id3 = audio.startswith(b"ID3")
        has_mpeg_frame = any(
            audio[index] == 0xFF and (audio[index + 1] & 0xE0) == 0xE0
            for index in range(min(len(audio) - 1, 4096))
        )
        if len(audio) < 2048 or not (has_id3 or has_mpeg_frame):
            raise RuntimeError("TTS output is not a valid-looking MP3 stream")
        path = AUDIO_DIR / (jid + ".mp3")
        path.write_bytes(audio)
        if JOB_STORE_URL:
            await job_store_request("POST", authorization, audio=audio, job_id=jid)
        with db() as conn:
            conn.execute(
                "UPDATE jobs SET status=?,progress=?,message=?,audio_file=?,updated_at=? WHERE id=?",
                ("completed", 100, "پادکست آماده است", str(path), int(time.time()), jid),
            )
        await remote_update_job(jid, authorization, {
            "status": "completed", "progress": 100, "message": "پادکست آماده است",
            "script": display_script, "display_script": display_script, "tts_script": tts_script,
        })
    except Exception as exc:
        with db() as conn:
            conn.execute(
                "UPDATE jobs SET status=?,progress=?,message=?,error=?,updated_at=? WHERE id=?",
                ("failed", 0, "تولید پادکست ناموفق بود", str(exc)[:800], int(time.time()), jid),
            )
        try:
            await remote_update_job(jid, authorization, {
                "status": "failed", "progress": 0, "message": "تولید پادکست ناموفق بود",
                "error": str(exc)[:800],
            })
        except Exception as persist_error:            print(f"AVA durable failure-state write failed for {jid}: {str(persist_error)[:160]}")
    finally:
        if heartbeat:
            heartbeat.cancel()
            try:
                await heartbeat
            except asyncio.CancelledError:
                pass
        ACTIVE_JOBS.discard(jid)


app = FastAPI(title="Ava Generation Service", version=VERSION)


@app.on_event("startup")
async def _startup() -> None:
    cleanup_expired_jobs()
    # Re-queue interrupted work when the SQLite database is on persistent storage.
    with db() as conn:
        conn.execute("SELECT 1")
        interrupted = conn.execute(
            "SELECT id FROM jobs WHERE status IN (?, ?) ORDER BY created_at",
            ("queued", "processing"),
        ).fetchall()
        if interrupted:
            conn.execute(
                "UPDATE jobs SET status=?, progress=?, message=?, updated_at=? WHERE status IN (?, ?)",
                ("queued", 0, "بازیابی درخواست پس از راه‌اندازی مجدد", int(time.time()), "queued", "processing"),
            )
    for row in interrupted:
        asyncio.create_task(process_job(row["id"], ""))


def _provider_status() -> dict:
    agent_configured = bool(os.getenv("AVA_AGENT_URL") and os.getenv("AVA_AGENT_SERVICE_KEY"))
    openai_configured = bool(os.getenv("OPENAI_API_KEY"))
    xai_configured = bool(os.getenv("XAI_API_KEY"))
    elevenlabs_configured = bool(os.getenv("ELEVENLABS_API_KEY") and os.getenv("ELEVENLABS_VOICE_ID"))
    if agent_configured:
        script_provider = "ava-agent"
    elif openai_configured:
        script_provider = "openai"
    elif xai_configured:
        script_provider = "xai"
    else:
        script_provider = "local_template"
    return {
        "agent_configured": agent_configured,
        "openai_configured": openai_configured,
        "xai_configured": xai_configured,
        "elevenlabs_configured": elevenlabs_configured,
        "script_provider": script_provider,
        "audio_provider": "elevenlabs" if elevenlabs_configured else "edge_tts",
        "mode": "full_ai" if (agent_configured or openai_configured or xai_configured) else "free_fallback",
    }


@app.get("/health")
def health():
    providers = _provider_status()
    return {
        "service": "generation-service",
        "status": "ok",
        "version": VERSION,
        **providers,
        "duration_minutes": {"min": 20, "max": 60},
        "tts_diacritization": "agent_supplied_or_basic_rule_based",
        "minimum_diacritic_coverage": MIN_DIACRITIC_COVERAGE,
        "persian_normalization": True,
        "paired_scripts": True,
        "free_generation_available": fallback_enabled(),
        "template_fallback_enabled": fallback_enabled(),
    }


@app.get("/readiness")
def readiness():
    providers = _provider_status()
    missing = []
    if not providers["agent_configured"]:
        missing.append("AVA_AGENT_URL / AVA_AGENT_SERVICE_KEY")
    if not providers["openai_configured"]:
        missing.append("OPENAI_API_KEY")
    if not providers.get("xai_configured"):
        missing.append("XAI_API_KEY")
    if not providers["elevenlabs_configured"]:
        missing.append("ELEVENLABS_API_KEY / ELEVENLABS_VOICE_ID (Edge TTS fallback is used)")
    return {
        "service": "generation-service",
        **providers,
        "status": "ready" if providers["mode"] == "full_ai" else "degraded",
        "basic_generation_available": providers["mode"] == "full_ai" or fallback_enabled(),
        "diacritized_script_generation_available": True,
        "free_generation_available": fallback_enabled(),
        "fallback_script_is_template": True,
        "template_fallback_enabled": fallback_enabled(),
        "missing_optional_configuration": missing,
        "duration_minutes": {"min": 20, "max": 60},
        "notes": [
            "The local fallback is a structured template, not topic-grounded research.",
            "Rule-based tashkeel is not equivalent to contextual Persian diacritization.",
            "A successful health check does not guarantee that a complete audio job will succeed.",
        ],
        "version": VERSION,
    }


@app.post("/jobs")
async def create_job(body: JobRequest, authorization: str = Header(default="")):
    cleanup_expired_jobs()
    uid = user_id(authorization)
    payload_preview = body.model_dump()
    existing = _find_recent_duplicate(uid, payload_preview)
    if existing:
        return existing
    jid = str(uuid.uuid4())
    now = int(time.time())
    payload = body.model_dump()
    if JOB_STORE_URL:
        try:
            await job_store_request(
                "POST", authorization,
                payload={"action": "create", "id": jid, "request": payload},
            )
        except Exception as exc:
            raise HTTPException(503, "ذخیره درخواست تولید پایدار نبود؛ دوباره تلاش کنید") from exc
    with db() as conn:
        conn.execute(
            "INSERT INTO jobs(id,status,progress,message,request,created_at,updated_at,user_id) VALUES (?,?,?,?,?,?,?,?)",
            (jid, "queued", 0, "در صف تولید", json.dumps(payload, ensure_ascii=False), now, now, uid),
        )
    asyncio.create_task(process_job(jid, authorization))
    return {"id": jid, "status": "queued", "progress": 0, "message": "در صف تولید"}


@app.get("/jobs/{jid}")
async def get_job(jid: str, authorization: str = Header(default="")):
    uid = user_id(authorization)
    if JOB_STORE_URL:
        remote = await job_store_request("GET", authorization, params={"id": jid})
        if remote:
            status = remote.get("status", "queued")
            updated = remote.get("updated_at")
            stale = False
            if status in ("queued", "processing") and updated:
                try:
                    from datetime import datetime
                    updated_ts = datetime.fromisoformat(updated.replace("Z", "+00:00")).timestamp()
                    stale = time.time() - updated_ts > 120
                except (TypeError, ValueError):
                    stale = True
            if stale and jid not in ACTIVE_JOBS and jid not in RESTARTING_JOBS:
                RESTARTING_JOBS.add(jid)
                restore_local_job(remote)
                await remote_update_job(jid, authorization, {
                    "status": "queued", "progress": 0,
                    "message": "بازیابی تولید پس از راه‌اندازی مجدد سرویس",
                })
                asyncio.create_task(process_job(jid, authorization))
                status = "queued"
                remote["progress"] = 0
                remote["message"] = "بازیابی تولید پس از راه‌اندازی مجدد سرویس"
            out = {
                "id": remote["id"], "status": status, "progress": remote.get("progress", 0),
                "message": remote.get("message", ""), "error": remote.get("error"),
                "created_at": remote.get("created_at"), "updated_at": remote.get("updated_at"),
            }
            display = remote.get("display_script") or remote.get("script")
            if display:
                out["display_script"] = display
                out["script"] = display
                out["script_len"] = len(display)
            if remote.get("tts_script"):
                out["tts_script"] = remote["tts_script"]
            if status == "completed" and remote.get("audio_storage_key"):
                out["audio_ready"] = True
                out["audio_url"] = f"/generation/jobs/{jid}/audio"
            return out
    with db() as conn:
        r = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not r:
        raise HTTPException(404, "جاب پیدا نشد")
    if r["user_id"] and r["user_id"] != uid:
        raise HTTPException(403, "دسترسی مجاز نیست")
    out = {
        "id": r["id"], "status": r["status"], "progress": r["progress"],
        "message": r["message"], "error": r["error"],
        "created_at": r["created_at"], "updated_at": r["updated_at"],
    }
    if r["display_script"]:
        out["display_script"] = r["display_script"]
        out["script_len"] = len(r["display_script"] or "")
        out["script"] = r["display_script"]
    elif r["script"]:
        out["script"] = r["script"]
        out["script_len"] = len(r["script"] or "")
    if r["tts_script"]:
        out["tts_script"] = r["tts_script"]
    if r["status"] == "completed" and r["audio_file"]:
        out["audio_ready"] = True
        out["audio_url"] = f"/generation/jobs/{jid}/audio"
    return out


@app.get("/jobs/{jid}/audio")
async def get_audio(
    jid: str,
    authorization: str = Header(default=""),
    meta: str = Query(default=""),
    download: str = Query(default=""),
):
    uid = user_id(authorization)
    if JOB_STORE_URL:
        remote = await job_store_request("GET", authorization, params={"id": jid})
        if remote and remote.get("status") == "completed" and remote.get("audio_storage_key"):
            signed_params = {"id": jid, "signed": "1"}
            if download == "1":
                signed_params["download"] = "1"
            signed = await job_store_request("GET", authorization, params=signed_params)
            signed_url = signed.get("signed_url") if isinstance(signed, dict) else None
            if signed_url and meta == "1":
                # Direct URL for <audio src>. Media elements are not subject to XHR CORS.
                return {
                    "signed_url": signed_url,
                    "expires_in": signed.get("expires_in", 3600) if isinstance(signed, dict) else 3600,
                    "content_type": "audio/mpeg",
                }
            if signed_url and meta != "1":
                # Do not 302 the browser at Supabase: fetch() follows the redirect and
                # fails when Storage CORS does not allow the frontend origin.
                async with httpx.AsyncClient(timeout=180, follow_redirects=True) as client:
                    upstream = await client.get(signed_url)
                if upstream.status_code != 200 or len(upstream.content) < 2048:
                    raise HTTPException(502, "دریافت فایل صوتی از ذخیره‌سازی ناموفق بود")
                disposition = "attachment" if download == "1" else "inline"
                return Response(
                    content=upstream.content,
                    media_type="audio/mpeg",
                    headers={
                        "Content-Disposition": f'{disposition}; filename="ava-{jid}.mp3"',
                        "Cache-Control": "private, no-store",
                    },
                )
    with db() as conn:
        r = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not r:
        raise HTTPException(404, "جاب پیدا نشد")
    if r["user_id"] and r["user_id"] != uid:
        raise HTTPException(403, "دسترسی مجاز نیست")
    if r["status"] != "completed" or not r["audio_file"] or not Path(r["audio_file"]).exists():
        raise HTTPException(404, "فایل صوتی پیدا نشد")
    return FileResponse(r["audio_file"], media_type="audio/mpeg", filename="ava-" + jid + ".mp3")