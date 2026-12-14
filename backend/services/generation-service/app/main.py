import asyncio, base64, hashlib, hmac, json, os, re, sqlite3, time, uuid
from pathlib import Path
import httpx
import edge_tts
import importlib.util
import urllib.request
import urllib.error

_LOCAL_SCRIPT_SPEC = importlib.util.spec_from_file_location('ava_local_script', Path(__file__).with_name('local_script.py'))
_LOCAL_SCRIPT = importlib.util.module_from_spec(_LOCAL_SCRIPT_SPEC)
_LOCAL_SCRIPT_SPEC.loader.exec_module(_LOCAL_SCRIPT)
local_persian_script = _LOCAL_SCRIPT.local_persian_script

_NORM_SPEC = importlib.util.spec_from_file_location('ava_persian_normalize', Path(__file__).with_name('persian_normalize.py'))
_NORM = importlib.util.module_from_spec(_NORM_SPEC)
_NORM_SPEC.loader.exec_module(_NORM)
normalize_persian = _NORM.normalize_persian
prepare_for_tts = _NORM.prepare_for_tts

_SET_SPEC = importlib.util.spec_from_file_location('ava_settings_logic', Path(__file__).with_name('settings_logic.py'))
_SET = importlib.util.module_from_spec(_SET_SPEC)
_SET_SPEC.loader.exec_module(_SET)
wants_dialogue = _SET.wants_dialogue
normalize_format = _SET.normalize_format
edge_voice_for = _SET.edge_voice_for
format_style_instruction = _SET.format_style_instruction

from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

DB = os.getenv('GENERATION_DB_PATH', '/tmp/ava-jobs.sqlite3')
SECRET = os.getenv('JWT_SECRET', '')

def user_id(auth):
    if not SECRET:
        return auth_service_user_id(auth)
    try:
        token = auth.removeprefix('Bearer ')
        h, p, s = token.split('.')
        expected = base64.urlsafe_b64encode(hmac.new(SECRET.encode(), (h + '.' + p).encode(), hashlib.sha256).digest()).rstrip(b'=').decode()
        data = json.loads(base64.urlsafe_b64decode(p + '=' * ((4 - len(p) % 4) % 4)))
        if not hmac.compare_digest(s, expected) or data.get('exp', 0) <= time.time() or not data.get('sub'):
            raise ValueError()
        return data['sub']
    except Exception:
        raise HTTPException(401, 'توکن نامعتبر یا منقضی شده است')

def auth_service_user_id(auth):
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "توکن ورود ارسال نشده است")
    auth_url = os.getenv("AUTH_SERVICE_URL", "https://ava-auth-service-4vux.onrender.com").rstrip("/")
    request = urllib.request.Request(auth_url + "/me", headers={"Authorization": auth})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not result.get("id"):
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
        return result["id"]
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise HTTPException(401, "توکن نامعتبر یا منقضی شده است")
        raise HTTPException(503, "سرویس احراز هویت موقتاً در دسترس نیست")
    except urllib.error.URLError:
        raise HTTPException(503, "ارتباط با سرویس احراز هویت برقرار نشد")

AUDIO_DIR = Path(os.getenv('AUDIO_STORAGE_DIR', '/tmp/ava-audio'))
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

def db():
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,status TEXT,progress INTEGER,message TEXT,request TEXT,podcast_id TEXT,script TEXT,audio_file TEXT,error TEXT,created_at INTEGER,updated_at INTEGER,user_id TEXT)')
    cols = {r[1] for r in c.execute('PRAGMA table_info(jobs)')}
    if 'user_id' not in cols:
        c.execute('ALTER TABLE jobs ADD COLUMN user_id TEXT')
    return c

class JobRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=1000)
    duration_minutes: int = Field(ge=20, le=60)
    format: str = 'مستند'
    tone: str = 'هوشمند و خودمانی'
    audience: str = 'علاقه‌مندان کنجکاو'
    speakers: int = Field(default=1, ge=1, le=3)
    voice_id: str = 'fa-default'
    sources: list[str] = []
    podcast_id: str | None = None

async def script_provider(req, jid=None):
    agent_url = os.getenv('AVA_AGENT_URL', '').rstrip('/')
    service_key = os.getenv('AVA_AGENT_SERVICE_KEY', '')
    agent_error = None
    dialogue = wants_dialogue(req)
    format_label = normalize_format(req.get('format', 'مستند'))

    if agent_url and service_key:
        try:
            payload = {
                'topic': req['topic'],
                'duration_minutes': req['duration_minutes'],
                'format': 'dialogue' if dialogue else format_label,
                'audience': req['audience'],
                'tone': req['tone'],
                'research': True,
                'generate_audio': False,
                'source_text': '\n'.join(req.get('sources', []))
            }
            headers = {'X-Service-Key': service_key}
            async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5)) as client:
                response = await client.post(agent_url + '/v1/jobs', json=payload, headers=headers)
                response.raise_for_status()
                job = response.json()
                job_id = job.get('job_id')
                if not job_id:
                    raise RuntimeError('Ava Agent returned an invalid job response')
                deadline = time.monotonic() + 900
                while time.monotonic() < deadline:
                    await asyncio.sleep(2)
                    status_response = await client.get(agent_url + '/v1/jobs/' + job_id, headers=headers)
                    status_response.raise_for_status()
                    status = status_response.json()
                    state = status.get('state')
                    if state == 'failed':
                        raise RuntimeError('Ava Agent failed: ' + str(status.get('error') or status.get('message') or 'unknown error'))
                    if state == 'cancelled':
                        raise RuntimeError('Ava Agent job was cancelled')
                    if state == 'completed':
                        result_response = await client.get(agent_url + '/v1/jobs/' + job_id + '/result', headers=headers)
                        result_response.raise_for_status()
                        result = result_response.json()
                        script = result.get('script')
                        if not isinstance(script, str) or len(script.strip()) < 200:
                            raise RuntimeError('Ava Agent completed without a valid podcast script')
                        return script
                raise RuntimeError('Ava Agent job timed out after 15 minutes')
        except Exception as exc:
            agent_error = str(exc)[:300]

    key = os.getenv('OPENAI_API_KEY')
    if not key:
        if jid:
            with db() as conn:
                conn.execute('UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?', (20, 'استفاده از قالب ساختاریافته محلی', int(time.time()), jid))
        return local_persian_script(req)

    # ~100 spoken words/min; section sizing for 20–60 min without padding
    target_words = req['duration_minutes'] * 100
    section_count = max(6, min(12, round(target_words / 550)))
    sections = []
    style = format_style_instruction(format_label)

    try:
        async with httpx.AsyncClient(timeout=240) as client:
            for index in range(section_count):
                prompt = (
                    f'You are writing a high-quality Persian podcast script.\n'
                    f'Section {index + 1} of {section_count}.\n'
                    f'Topic: {req["topic"]}\n'
                    f'Format: {format_label}\n'
                    f'Tone: {req["tone"]}\n'
                    f'Audience: {req["audience"]}\n'
                    f'Speakers: {"two hosts" if dialogue else "one host"}\n'
                    f'Target episode length: {req["duration_minutes"]} minutes.\n'
                    f'{style}\n\n'
                    f'STRICT RULES:\n'
                    f'- Write ONLY this section in natural spoken Persian.\n'
                    f'- Do NOT repeat previous ideas or pad with filler.\n'
                    f'- Each section must add a NEW angle or example.\n'
                    f'- Aim for roughly 450-650 spoken words.\n'
                    f'- Prefer a shorter genuine section over repetition.\n'
                )
                if index == 0:
                    prompt += '- Open with a strong hook and introduce the topic.\n'
                else:
                    prompt += '- Continue naturally; do not restart the intro.\n'

                if dialogue:
                    prompt += (
                        '- Natural two-host conversation.\n'
                        '- Label turns with «مجری اول:» and «مجری دوم:».\n'
                        '- Both hosts contribute and react; no mechanical alternation.\n'
                    )
                else:
                    prompt += '- Single-host narration only. No speaker labels.\n'

                prompt += 'Return only the Persian text of this section.'
                if agent_error:
                    prompt += '\nResearch agent unavailable; do not invent citations.'

                response = await client.post(
                    'https://api.openai.com/v1/chat/completions',
                    headers={'Authorization': 'Bearer ' + key},
                    json={
                        'model': os.getenv('OPENAI_MODEL', 'gpt-4o-mini'),
                        'messages': [{'role': 'user', 'content': prompt}],
                        'temperature': 0.7,
                        'max_tokens': 3200
                    }
                )
                response.raise_for_status()
                section = response.json()['choices'][0]['message']['content']
                if not isinstance(section, str) or len(section.strip()) < 200:
                    raise RuntimeError('AI provider returned an empty or too-short script section')
                sections.append(section.strip())
                if jid:
                    with db() as conn:
                        conn.execute(
                            'UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?',
                            (5 + int(35 * (index + 1) / section_count),
                             f'در حال نوشتن بخش {index + 1} از {section_count}',
                             int(time.time()), jid)
                        )
        return '\n\n'.join(sections)
    except Exception:
        if jid:
            with db() as conn:
                conn.execute('UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?',
                             (25, 'سرویس هوش مصنوعی موقتاً در دسترس نبود؛ استفاده از قالب ساختاریافته', int(time.time()), jid))
        return local_persian_script(req)

def audio_segments(script, dialogue=False):
    segments = []
    current_speaker = 1
    current = ''
    for line in script.splitlines():
        speaker = current_speaker
        text = line.strip()
        if dialogue:
            match = re.match(r'^(?:مجری|گوینده|Speaker)\s*(اول|دوم|1|2)\s*[:：-]\s*(.*)$', text, re.I)
            if match:
                speaker = 2 if match.group(1) in ('دوم', '2') else 1
                text = match.group(2).strip()
        if not text:
            if current:
                segments.append((current, current_speaker))
                current = ''
            continue
        if current and (speaker != current_speaker or len(current) + len(text) > 2200):
            segments.append((current, current_speaker))
            current = ''
        current_speaker = speaker
        current = (current + '\n' + text).strip()
    if current:
        segments.append((current, current_speaker))

    normalized = []
    for text, sp in (segments or [(script, 1)]):
        for chunk in prepare_for_tts(text, max_chunk_chars=2200):
            normalized.append((chunk, sp))
    return normalized

async def audio_provider(script, req, jid=None):
    voice_id = req.get('voice_id') or 'fa-default'
    dialogue = wants_dialogue(req)
    key = os.getenv('ELEVENLABS_API_KEY')
    female_voice = os.getenv('ELEVENLABS_VOICE_ID')
    male_voice = os.getenv('ELEVENLABS_MALE_VOICE_ID')
    use_eleven = bool(key and (
        (dialogue and male_voice and female_voice)
        or (voice_id == 'fa-male' and male_voice)
        or (voice_id != 'fa-male' and female_voice)
    ))

    segments = audio_segments(script, dialogue=dialogue)
    output = []

    if use_eleven:
        async with httpx.AsyncClient(timeout=600) as client:
            for index, (chunk, speaker) in enumerate(segments):
                if dialogue or voice_id == 'fa-mixed':
                    voice = male_voice if speaker == 2 else female_voice
                elif voice_id == 'fa-male':
                    voice = male_voice
                else:
                    voice = female_voice
                if jid:
                    with db() as conn:
                        conn.execute('UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?',
                                     (50 + int(45 * (index + 1) / max(1, len(segments))),
                                      f'در حال تولید صوت، بخش {index + 1} از {len(segments)}',
                                      int(time.time()), jid))
                response = await client.post(
                    'https://api.elevenlabs.io/v1/text-to-speech/' + voice,
                    headers={'xi-api-key': key, 'Accept': 'audio/mpeg', 'Content-Type': 'application/json'},
                    json={
                        'text': chunk,
                        'model_id': os.getenv('ELEVENLABS_MODEL', 'eleven_multilingual_v2'),
                        'voice_settings': {'stability': 0.42, 'similarity_boost': 0.78}
                    }
                )
                response.raise_for_status()
                if not response.content:
                    raise RuntimeError('ElevenLabs returned an empty audio segment')
                output.append(response.content)
        audio = b''.join(output)
        if len(audio) < 2048:
            raise RuntimeError('ElevenLabs returned an empty audio file')
        return audio

    for index, (chunk, speaker) in enumerate(segments):
        neural_voice = edge_voice_for(speaker, voice_id, dialogue)
        if jid:
            with db() as conn:
                conn.execute('UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?',
                             (50 + int(45 * (index + 1) / max(1, len(segments))),
                              f'در حال تولید صوت، بخش {index + 1} از {len(segments)}',
                              int(time.time()), jid))
        communicate = edge_tts.Communicate(chunk, neural_voice, rate='+0%', volume='+0%', pitch='+0Hz')
        audio_path = AUDIO_DIR / (str(uuid.uuid4()) + '.mp3')
        await communicate.save(str(audio_path))
        if not audio_path.exists() or audio_path.stat().st_size < 512:
            raise RuntimeError('Edge Persian neural TTS returned an empty audio segment')
        output.append(audio_path.read_bytes())

    audio = b''.join(output)
    if len(audio) < 2048:
        raise RuntimeError('Persian neural TTS returned an empty audio file')
    return audio

def cancelled(jid):
    with db() as c:
        r = c.execute('SELECT status FROM jobs WHERE id=?', (jid,)).fetchone()
    return bool(r and r['status'] == 'cancelled')

async def process(jid):
    with db() as c:
        c.execute("UPDATE jobs SET status='processing',progress=5,message='در حال نوشتن متن پادکست',updated_at=? WHERE id=?", (int(time.time()), jid))
        row = c.execute('SELECT request FROM jobs WHERE id=?', (jid,)).fetchone()
    req = json.loads(row['request'])
    try:
        script = await script_provider(req, jid)
        script = normalize_persian(script)
        with db() as c:
            c.execute('UPDATE jobs SET progress=50,message=?,script=?,updated_at=? WHERE id=?',
                      ('متن آماده شد؛ در حال آماده‌سازی تلفظ فارسی و تولید صوت', script, int(time.time()), jid))
        if cancelled(jid):
            return
        audio = await audio_provider(script, req, jid)
        if cancelled(jid):
            return
        file = AUDIO_DIR / (jid + '.mp3')
        file.write_bytes(audio)
        if req.get('podcast_id') and os.getenv('PODCAST_SERVICE_URL'):
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.patch(
                    os.getenv('PODCAST_SERVICE_URL').rstrip('/') + '/projects/' + req['podcast_id'],
                    json={'status': 'completed', 'script': script, 'audio_url': '/generation/jobs/' + jid + '/audio'},
                    headers={'Authorization': req.get('authorization', '')}
                )
                r.raise_for_status()
        req.pop('authorization', None)
        with db() as c:
            c.execute("UPDATE jobs SET status='completed',progress=100,message='پادکست آماده پخش است',audio_file=?,request=?,updated_at=? WHERE id=?",
                      (str(file), json.dumps(req, ensure_ascii=False), int(time.time()), jid))
    except Exception as e:
        req.pop('authorization', None)
        with db() as c:
            c.execute("UPDATE jobs SET status='failed',progress=0,message='تولید پادکست ناموفق بود',error=?,request=?,updated_at=? WHERE id=?",
                      (str(e)[:1000], json.dumps(req, ensure_ascii=False), int(time.time()), jid))

app = FastAPI(title='Ava Generation Service', version='1.4')
_worker_task = None

async def durable_job_worker():
    while True:
        jid = None
        with db() as conn:
            row = conn.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY created_at ASC LIMIT 1").fetchone()
            if row:
                jid = row['id']
                claimed = conn.execute("UPDATE jobs SET status='processing',progress=1,message='در حال آماده‌سازی صف تولید',updated_at=? WHERE id=? AND status='queued'", (int(time.time()), jid))
                if not claimed.rowcount:
                    jid = None
        if jid:
            await process(jid)
        else:
            await asyncio.sleep(2)

@app.on_event('startup')
async def start_durable_worker():
    global _worker_task
    with db() as conn:
        conn.execute("UPDATE jobs SET status='queued',progress=0,message='پس از راه‌اندازی مجدد، تولید از صف ادامه پیدا می‌کند',updated_at=? WHERE status='processing'", (int(time.time()),))
    _worker_task = asyncio.create_task(durable_job_worker())

@app.on_event('shutdown')
async def stop_durable_worker():
    global _worker_task
    if _worker_task:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None

@app.get('/')
def root():
    return {'service': 'Ava Generation Service', 'status': 'ok', 'health': '/health', 'readiness': '/readiness', 'api_docs': '/docs'}

@app.get('/health')
def health():
    agent_configured = bool(os.getenv('AVA_AGENT_URL') and os.getenv('AVA_AGENT_SERVICE_KEY'))
    openai_configured = bool(os.getenv('OPENAI_API_KEY'))
    elevenlabs_configured = bool(os.getenv('ELEVENLABS_API_KEY') and (os.getenv('ELEVENLABS_VOICE_ID') or os.getenv('ELEVENLABS_MALE_VOICE_ID')))
    return {
        'service': 'generation-service',
        'status': 'ok',
        'script_provider': 'ava-agent' if agent_configured else 'openai' if openai_configured else 'structured_local_template',
        'agent_configured': agent_configured,
        'openai_configured': openai_configured,
        'audio_provider': 'elevenlabs' if elevenlabs_configured else 'edge_tts_persian_neural',
        'duration_minutes': {'min': 20, 'max': 60},
        'settings_respected': ['duration', 'format', 'speakers', 'voice_id', 'tone'],
        'persian_normalization': True,
        'repetition_padding_removed': True
    }

@app.get('/readiness')
def readiness():
    status = health()
    return {
        'service': 'generation-service',
        'mode': 'full_ai' if status['agent_configured'] or status['openai_configured'] else 'structured_local',
        'basic_generation_available': True,
        'duration_minutes': status['duration_minutes'],
        'settings_respected': status['settings_respected'],
        'notes': [
            'Minimum duration is 20 minutes; maximum is 60 minutes.',
            'format/speakers/voice/tone/duration are applied in script + TTS',
            'speakers=2 or format=گفتگو or voice=fa-mixed forces dialogue + two voices',
            'No repetitive paragraph padding'
        ]
    }

@app.post('/jobs', status_code=202)
def create_job(req: JobRequest, authorization: str = Header(default='')):
    uid = user_id(authorization)
    jid = str(uuid.uuid4())
    now = int(time.time())
    payload = {**req.model_dump(), 'authorization': authorization, 'user_id': uid}
    with db() as c:
        c.execute('INSERT INTO jobs(id,status,progress,message,request,podcast_id,script,audio_file,error,created_at,updated_at,user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                  (jid, 'queued', 0, 'در صف تولید', json.dumps(payload, ensure_ascii=False), req.podcast_id, None, None, None, now, now, uid))
    return {'id': jid, 'status': 'queued', 'progress': 0, 'message': 'درخواست ثبت شد و وارد صف پایدار تولید شد'}

@app.get('/jobs/{jid}')
def get_job(jid: str, authorization: str = Header(default='')):
    uid = user_id(authorization)
    with db() as c:
        r = c.execute('SELECT * FROM jobs WHERE id=? AND user_id=?', (jid, uid)).fetchone()
    if not r:
        raise HTTPException(404, 'درخواست تولید پیدا نشد')
    out = {'id': r['id'], 'status': r['status'], 'progress': r['progress'], 'message': r['message'], 'podcast_id': r['podcast_id'], 'script': r['script'], 'error': r['error']}
    if r['status'] == 'completed':
        out['audio_url'] = '/generation/jobs/' + jid + '/audio'
    return out

@app.post('/jobs/{jid}/cancel')
def cancel(jid: str, authorization: str = Header(default='')):
    uid = user_id(authorization)
    with db() as c:
        cur = c.execute("UPDATE jobs SET status='cancelled',message='درخواست لغو شد',updated_at=? WHERE id=? AND user_id=? AND status IN ('queued','processing')", (int(time.time()), jid, uid))
    if not cur.rowcount:
        raise HTTPException(409, 'این درخواست قابل لغو نیست')
    return get_job(jid, authorization)

@app.get('/jobs/{jid}/audio')
def audio(jid: str, authorization: str = Header(default='')):
    uid = user_id(authorization)
    with db() as c:
        r = c.execute('SELECT status,audio_file FROM jobs WHERE id=? AND user_id=?', (jid, uid)).fetchone()
    if not r:
        raise HTTPException(404, 'درخواست پیدا نشد')
    if r['status'] != 'completed' or not r['audio_file']:
        raise HTTPException(409, 'فایل صوت هنوز آماده نیست')
    return FileResponse(r['audio_file'], media_type='audio/mpeg', filename='ava-' + jid + '.mp3')

@app.get('/jobs/{jid}/audio/public')
async def public_audio(jid: str):
    podcast_service = os.getenv('PODCAST_SERVICE_URL', '').rstrip('/')
    if not podcast_service:
        raise HTTPException(503, 'Podcast service is not configured')
    with db() as c:
        r = c.execute('SELECT status,audio_file,podcast_id FROM jobs WHERE id=?', (jid,)).fetchone()
    if not r or r['status'] != 'completed' or not r['audio_file'] or not r['podcast_id']:
        raise HTTPException(404, 'پادکست عمومی پیدا نشد')
    async with httpx.AsyncClient(timeout=10) as client:
        try:
            response = await client.get(podcast_service + '/public/' + r['podcast_id'])
            if response.status_code != 200:
                raise HTTPException(404, 'پادکست عمومی پیدا نشد')
        except httpx.RequestError:
            raise HTTPException(503, 'سرویس پادکست در دسترس نیست')
    return FileResponse(r['audio_file'], media_type='audio/mpeg', filename='ava-' + jid + '.mp3')
