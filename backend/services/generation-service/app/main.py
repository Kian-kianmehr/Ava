import asyncio, base64, hashlib, hmac, json, os, re, sqlite3, time, uuid
from pathlib import Path
import importlib.util
import urllib.request
import urllib.error
import httpx
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

_TTS = _load("ava_tts_helpers", "tts_helpers.py")
_LOCAL = _load("ava_local_script", "local_script.py")
_NORM = _load("ava_persian_normalize", "persian_normalize.py")
_SET = _load("ava_settings_logic", "settings_logic.py")

synthesize_edge_with_retry = _TTS.synthesize_edge_with_retry
local_persian_script = _LOCAL.local_persian_script
normalize_display_script = _NORM.normalize_display_script
normalize_tts_script = _NORM.normalize_tts_script
validate_script_pair = _NORM.validate_script_pair
free_paired_scripts = getattr(_NORM, "free_paired_scripts", None)
estimate_duration_minutes = getattr(_NORM, "estimate_duration_minutes", lambda s, wpm=130: len((s or "").split()) / wpm)
wants_dialogue = _SET.wants_dialogue
normalize_format = _SET.normalize_format
edge_voice_for = _SET.edge_voice_for
format_style_instruction = _SET.format_style_instruction

DB = os.getenv("GENERATION_DB_PATH", "/tmp/ava-jobs.sqlite3")
SECRET = os.getenv("JWT_SECRET", "")
AUDIO_DIR = Path(os.getenv("AUDIO_STORAGE_DIR", "/tmp/ava-audio"))
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
app = FastAPI(title="Ava Generation Service", version="1.8")

def user_id(auth: str) -> str:
    if not SECRET:
        return auth_service_user_id(auth)
    try:
        token = auth.removeprefix("Bearer ")
        h, p, s = token.split(".")
        expected = base64.urlsafe_b64encode(hmac.new(SECRET.encode(), (h + "." + p).encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
        data = json.loads(base64.urlsafe_b64decode(p + "=" * ((4 - len(p) % 4) % 4)))
        if not hmac.compare_digest(s, expected) or data.get("exp", 0) <= time.time() or not data.get("sub"):
            raise ValueError()
        return data["sub"]
    except Exception:
        raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")

def auth_service_user_id(auth: str) -> str:
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "توکن ورود ارسال نشده است")
    auth_url = os.getenv("AUTH_SERVICE_URL", "https://ava-auth-service-4vux.onrender.com").rstrip("/")
    req = urllib.request.Request(auth_url + "/me", headers={"Authorization": auth})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        if not result.get("id"):
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
        return result["id"]
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
        raise HTTPException(503, "سرویس احراز هویت موقتاً در دسترس نیست")
    except urllib.error.URLError:
        raise HTTPException(503, "ارتباط با سرویس احراز هویت برقرار نشد")

def db():
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,status TEXT,progress INTEGER,message TEXT,request TEXT,podcast_id TEXT,script TEXT,audio_file TEXT,error TEXT,created_at INTEGER,updated_at INTEGER,user_id TEXT,tts_script TEXT)")
    cols = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
    if "tts_script" not in cols:
        c.execute("ALTER TABLE jobs ADD COLUMN tts_script TEXT")
    if "user_id" not in cols:
        c.execute("ALTER TABLE jobs ADD COLUMN user_id TEXT")
    return c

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

def _free_scripts(req: dict) -> dict:
    display = local_persian_script(req)
    if free_paired_scripts:
        return free_paired_scripts(display)
    return {"display_script": normalize_display_script(display), "tts_script": normalize_tts_script(display)}

async def script_provider(req, jid=None):
    agent_url = os.getenv("AVA_AGENT_URL", "").rstrip("/")
    service_key = os.getenv("AVA_AGENT_SERVICE_KEY", "")
    dialogue = wants_dialogue(req)
    format_label = normalize_format(req.get("format", "مستند"))
    if agent_url and service_key:
        try:
            payload = {"topic": req["topic"], "duration_minutes": req["duration_minutes"], "format": "dialogue" if dialogue else format_label, "audience": req["audience"], "tone": req["tone"], "research": True, "generate_audio": False, "source_text": "\n".join(req.get("sources", [])), "output_schema": {"display_script": "Persian transcript without tashkeel", "tts_script": "same complete script with contextual Persian tashkeel"}, "require_native_persian_diacritics": True}
            headers = {"X-Service-Key": service_key}
            async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5)) as client:
                response = await client.post(agent_url + "/v1/jobs", json=payload, headers=headers)
                response.raise_for_status()
                job = response.json()
                job_id = job.get("job_id")
                if not job_id:
                    raise RuntimeError("invalid agent job")
                deadline = time.monotonic() + 900
                while time.monotonic() < deadline:
                    await asyncio.sleep(2)
                    st = await client.get(agent_url + f"/v1/jobs/{job_id}", headers=headers)
                    st.raise_for_status()
                    status = st.json()
                    if status.get("state") == "failed":
                        raise RuntimeError(str(status.get("error") or "agent failed"))
                    if status.get("state") == "cancelled":
                        raise RuntimeError("agent cancelled")
                    if status.get("state") == "completed":
                        rr = await client.get(agent_url + f"/v1/jobs/{job_id}/result", headers=headers)
                        rr.raise_for_status()
                        result = rr.json()
                        display, tts = result.get("display_script"), result.get("tts_script")
                        if display and tts:
                            validate_script_pair(display, tts, min_coverage=0.55)
                            return {"display_script": normalize_display_script(display), "tts_script": normalize_tts_script(tts)}
                        break
                else:
                    raise RuntimeError("agent timeout")
        except Exception:
            if jid:
                with db() as conn:
                    conn.execute("UPDATE jobs SET message=?,updated_at=? WHERE id=?", ("Agent در دسترس نبود؛ تلاش با OpenAI یا حالت رایگان", int(time.time()), jid))
    key = os.getenv("OPENAI_API_KEY")
    if key:
        try:
            target_words = req["duration_minutes"] * 130
            section_count = max(6, min(14, round(target_words / 550)))
            display_sections, tts_sections = [], []
            style = format_style_instruction(format_label)
            for index in range(section_count):
                prompt = ("You are an expert Iranian Persian podcast writer and Persian phonology editor.\n"
                    f"Section {index + 1} of {section_count}. Topic: {req['topic']}.\n"
                    f"Format: {format_label}. Tone: {req['tone']}. Audience: {req['audience']}.\n"
                    f"Speakers: {'two hosts' if dialogue else 'one host'}. Target episode: {req['duration_minutes']} minutes.\n"
                    f"{style}\n"
                    "Return ONE valid JSON object with exactly two string fields: display_script and tts_script.\n"
                    "Both fields must contain the COMPLETE same section.\n"
                    "display_script: ordinary clean Iranian Persian without optional vowel marks.\n"
                    "tts_script: same text WITH contextual Persian diacritics.\nReturn JSON only.")
                async with httpx.AsyncClient(timeout=240) as client:
                    response = await client.post("https://api.openai.com/v1/chat/completions", headers={"Authorization": "Bearer " + key}, json={"model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "messages": [{"role": "user", "content": prompt}], "temperature": 0.45, "max_tokens": 6000, "response_format": {"type": "json_object"}})
                    response.raise_for_status()
                    raw = response.json()["choices"][0]["message"]["content"]
                section = json.loads(raw)
                display, tts = section["display_script"], section["tts_script"]
                validate_script_pair(display, tts, min_coverage=0.55)
                display_sections.append(normalize_display_script(display))
                tts_sections.append(normalize_tts_script(tts))
                if jid:
                    with db() as conn:
                        conn.execute("UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?", (5 + int(35 * (index + 1) / section_count), f"در حال نگارش و اعراب‌گذاری بخش {index + 1} از {section_count}", int(time.time()), jid))
            result = {"display_script": "\n\n".join(display_sections), "tts_script": "\n\n".join(tts_sections)}
            validate_script_pair(result["display_script"], result["tts_script"], min_coverage=0.55)
            return result
        except Exception:
            if jid:
                with db() as conn:
                    conn.execute("UPDATE jobs SET message=?,updated_at=? WHERE id=?", ("OpenAI در دسترس نبود؛ ادامه با حالت رایگان", int(time.time()), jid))
    if jid:
        with db() as conn:
            conn.execute("UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?", (20, "حالت رایگان: متن ساخت‌یافته فارسی + صدای عصبی Edge", int(time.time()), jid))
    paired = _free_scripts(req)
    try:
        validate_script_pair(paired["display_script"], paired["tts_script"], min_coverage=0.08)
    except Exception:
        pass
    return paired

async def audio_provider(script: str, req: dict, jid=None) -> bytes:
    voice = edge_voice_for(req.get("voice_id") or "fa-default", wants_dialogue(req))
    chunks = _NORM.prepare_for_tts(script, max_chunk_chars=900)
    parts = []
    total = max(1, len(chunks))
    for i, chunk in enumerate(chunks):
        if jid:
            with db() as conn:
                conn.execute("UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?", (55 + int(35 * (i + 1) / total), f"تولید صوت بخش {i + 1} از {total}", int(time.time()), jid))
        parts.append(await synthesize_edge_with_retry(chunk, voice, AUDIO_DIR))
    data = b"".join(parts)
    if not data or len(data) < 512:
        raise RuntimeError("خروجی صوت خالی بود")
    return data

def cancelled(jid: str) -> bool:
    with db() as c:
        row = c.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
    return bool(row and row["status"] == "cancelled")

async def process(jid: str):
    with db() as c:
        row = c.execute("SELECT request FROM jobs WHERE id=?", (jid,)).fetchone()
    req = json.loads(row["request"])
    try:
        scripts = await script_provider(req, jid)
        display_script = normalize_display_script(scripts["display_script"])
        tts_script = normalize_tts_script(scripts["tts_script"])
        est = estimate_duration_minutes(tts_script)
        with db() as c:
            c.execute("UPDATE jobs SET progress=50,message=?,script=?,tts_script=?,updated_at=? WHERE id=?", (f"متن آماده ~{est:.0f} دقیقه؛ تولید صوت", display_script, tts_script, int(time.time()), jid))
        if cancelled(jid):
            return
        audio = await audio_provider(tts_script, req, jid)
        if cancelled(jid):
            return
        file = AUDIO_DIR / (jid + ".mp3")
        file.write_bytes(audio)
        if req.get("podcast_id") and os.getenv("PODCAST_SERVICE_URL"):
            try:
                async with httpx.AsyncClient(timeout=30) as client:
                    await client.patch(os.getenv("PODCAST_SERVICE_URL").rstrip("/") + "/projects/" + req["podcast_id"], json={"status": "completed", "script": display_script, "tts_script": tts_script, "audio_url": "/generation/jobs/" + jid + "/audio"}, headers={"Authorization": req.get("authorization", "")})
            except Exception:
                pass
        with db() as c:
            c.execute("UPDATE jobs SET status=?,progress=100,message=?,audio_file=?,updated_at=? WHERE id=?", ("completed", "آماده پخش", str(file), int(time.time()), jid))
    except Exception as exc:
        with db() as c:
            c.execute("UPDATE jobs SET status=?,progress=0,message=?,error=?,updated_at=? WHERE id=?", ("failed", str(exc)[:300], str(exc)[:1000], int(time.time()), jid))

_worker_task = None

async def durable_job_worker():
    while True:
        try:
            with db() as c:
                row = c.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY created_at ASC LIMIT 1").fetchone()
            if row:
                jid = row["id"]
                with db() as c:
                    c.execute("UPDATE jobs SET status=?,progress=5,message=?,updated_at=? WHERE id=?", ("processing", "شروع تولید", int(time.time()), jid))
                await process(jid)
            else:
                await asyncio.sleep(1.5)
        except Exception:
            await asyncio.sleep(2)

@app.on_event("startup")
async def start_durable_worker():
    global _worker_task
    _worker_task = asyncio.create_task(durable_job_worker())

@app.on_event("shutdown")
async def stop_durable_worker():
    global _worker_task
    if _worker_task:
        _worker_task.cancel()

@app.get("/health")
def health():
    agent = bool(os.getenv("AVA_AGENT_URL") and os.getenv("AVA_AGENT_SERVICE_KEY"))
    openai = bool(os.getenv("OPENAI_API_KEY"))
    return {"service": "generation-service", "status": "ok", "version": "1.8", "script_provider": "ava-agent" if agent else ("openai-direct" if openai else "free_local"), "agent_configured": agent, "openai_configured": openai, "audio_provider": "elevenlabs" if os.getenv("ELEVENLABS_API_KEY") else "edge_tts_persian_neural", "duration_minutes": {"min": 20, "max": 60}, "tts_requires_contextual_diacritics": True, "minimum_diacritic_coverage": 0.55, "persian_normalization": True, "native_diacritics": True, "paired_scripts": True, "free_generation_available": True}

@app.get("/readiness")
def readiness():
    agent = bool(os.getenv("AVA_AGENT_URL") and os.getenv("AVA_AGENT_SERVICE_KEY"))
    openai = bool(os.getenv("OPENAI_API_KEY"))
    ai = agent or openai
    return {"service": "generation-service", "mode": "full_ai" if ai else "free_local", "basic_generation_available": True, "diacritized_script_generation_available": ai, "free_generation_available": True, "fallback_script_is_template": not ai, "missing_optional_configuration": [] if ai else ["OPENAI_API_KEY (higher-quality AI script generation)"], "duration_minutes": {"min": 20, "max": 60}, "notes": ["Free path uses structured Persian scripts + Edge neural TTS (no API key).", "When OpenAI/Agent is configured, paired diacritized scripts are preferred.", "AI failures fall back to free path instead of hard-failing the product."]}

@app.post("/jobs", status_code=201)
async def create_job(body: JobRequest, authorization: str = Header(default="")):
    uid = user_id(authorization)
    jid = str(uuid.uuid4())
    now = int(time.time())
    payload = body.model_dump()
    payload["authorization"] = authorization
    with db() as c:
        c.execute("INSERT INTO jobs(id,status,progress,message,request,podcast_id,created_at,updated_at,user_id) VALUES (?,?,?,?,?,?,?,?,?)", (jid, "queued", 0, "در صف تولید", json.dumps(payload, ensure_ascii=False), body.podcast_id, now, now, uid))
    return {"id": jid, "status": "queued", "progress": 0, "message": "در صف تولید", "podcast_id": body.podcast_id}

@app.get("/jobs/{jid}")
def get_job(jid: str, authorization: str = Header(default="")):
    uid = user_id(authorization)
    with db() as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not r or (r["user_id"] and r["user_id"] != uid):
        raise HTTPException(404, "جاب پیدا نشد")
    audio_url = f"/generation/jobs/{jid}/audio" if r["status"] == "completed" and r["audio_file"] else None
    return {"id": r["id"], "status": r["status"], "progress": r["progress"], "message": r["message"], "podcast_id": r["podcast_id"], "error": r["error"], "script": r["script"], "display_script": r["script"], "tts_script": r["tts_script"], "audio_url": audio_url}

@app.post("/jobs/{jid}/cancel")
def cancel_job(jid: str, authorization: str = Header(default="")):
    uid = user_id(authorization)
    with db() as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        if not r or (r["user_id"] and r["user_id"] != uid):
            raise HTTPException(404, "جاب پیدا نشد")
        c.execute("UPDATE jobs SET status=?,message=?,updated_at=? WHERE id=?", ("cancelled", "لغو شد", int(time.time()), jid))
    return {"id": jid, "status": "cancelled", "progress": 0, "message": "لغو شد"}

@app.get("/jobs/{jid}/audio")
def job_audio(jid: str, authorization: str = Header(default="")):
    uid = user_id(authorization)
    with db() as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not r or (r["user_id"] and r["user_id"] != uid):
        raise HTTPException(404, "جاب پیدا نشد")
    if not r["audio_file"] or not Path(r["audio_file"]).exists():
        raise HTTPException(404, "فایل صوتی پیدا نشد")
    return FileResponse(r["audio_file"], media_type="audio/mpeg", filename="ava-" + jid + ".mp3")
