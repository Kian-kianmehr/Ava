import asyncio, base64, hashlib, hmac, json, os, re, sqlite3, time, uuid
from pathlib import Path
import httpx
import edge_tts
import importlib.util
import urllib.request
import urllib.error

_TTS_SPEC = importlib.util.spec_from_file_location('ava_tts_helpers', Path(__file__).with_name('tts_helpers.py'))
_TTS = importlib.util.module_from_spec(_TTS_SPEC)
_TTS_SPEC.loader.exec_module(_TTS)
synthesize_edge_with_retry = _TTS.synthesize_edge_with_retry

_LOCAL_SCRIPT_SPEC = importlib.util.spec_from_file_location('ava_local_script', Path(__file__).with_name('local_script.py'))
_LOCAL_SCRIPT = importlib.util.module_from_spec(_LOCAL_SCRIPT_SPEC)
_LOCAL_SCRIPT_SPEC.loader.exec_module(_LOCAL_SCRIPT)
local_persian_script = _LOCAL_SCRIPT.local_persian_script

_NORM_SPEC = importlib.util.spec_from_file_location('ava_persian_normalize', Path(__file__).with_name('persian_normalize.py'))
_NORM = importlib.util.module_from_spec(_NORM_SPEC)
_NORM_SPEC.loader.exec_module(_NORM)
normalize_persian = _NORM.normalize_persian
normalize_display_script = _NORM.normalize_display_script
normalize_tts_script = _NORM.normalize_tts_script
validate_script_pair = _NORM.validate_script_pair
has_persian_diacritics = _NORM.has_persian_diacritics
prepare_for_tts = _NORM.prepare_for_tts
estimate_duration_minutes = getattr(_NORM, 'estimate_duration_minutes', lambda s, wpm=130: len((s or '').split()) / wpm)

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
    c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,status TEXT,progress INTEGER,message TEXT,request TEXT,podcast_id TEXT,script TEXT,audio_file TEXT,error TEXT,created_at INTEGER,updated_at INTEGER,user_id TEXT,tts_script TEXT)')
    if 'tts_script' not in {r[1] for r in c.execute('PRAGMA table_info(jobs)')}: c.execute('ALTER TABLE jobs ADD COLUMN tts_script TEXT')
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
    """Generate paired Persian transcripts. The LLM authors both versions in the same generation."""
    agent_url = os.getenv('AVA_AGENT_URL', '').rstrip('/')
    service_key = os.getenv('AVA_AGENT_SERVICE_KEY', '')
    dialogue = wants_dialogue(req)
    format_label = normalize_format(req.get('format', 'مستند'))
    if agent_url and service_key:
        try:
            payload = {
                'topic': req['topic'], 'duration_minutes': req['duration_minutes'],
                'format': 'dialogue' if dialogue else format_label,
                'audience': req['audience'], 'tone': req['tone'], 'research': True,
                'generate_audio': False, 'source_text': '\n'.join(req.get('sources', [])),
                'output_schema': {'display_script': 'Persian transcript without tashkeel', 'tts_script': 'same complete script with contextual Persian tashkeel'},
                'require_native_persian_diacritics': True
            }
            headers = {'X-Service-Key': service_key}
            async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5)) as client:
                response = await client.post(agent_url + '/v1/jobs', json=payload, headers=headers)
                response.raise_for_status()
                job = response.json()
                job_id = job.get('job_id')
                if not job_id: raise RuntimeError('Ava Agent returned an invalid job response')
                deadline = time.monotonic() + 900
                while time.monotonic() < deadline:
                    await asyncio.sleep(2)
                    status_response = await client.get(agent_url + '/v1/jobs/' + job_id, headers=headers)
                    status_response.raise_for_status()
                    status = status_response.json()
                    if status.get('state') == 'failed': raise RuntimeError('Ava Agent failed: ' + str(status.get('error') or status.get('message') or 'unknown error'))
                    if status.get('state') == 'cancelled': raise RuntimeError('Ava Agent job was cancelled')
                    if status.get('state') == 'completed':
                        result_response = await client.get(agent_url + '/v1/jobs/' + job_id + '/result', headers=headers)
                        result_response.raise_for_status()
                        result = result_response.json()
                        display = result.get('display_script')
                        tts = result.get('tts_script')
                        if display and tts:
                            validate_script_pair(display, tts)
                            return {'display_script': normalize_display_script(display), 'tts_script': normalize_tts_script(tts)}
                        # Never silently pass an unvowelled Agent script to TTS.
                        break
                else:
                    raise RuntimeError('Ava Agent job timed out after 15 minutes')
        except Exception as exc:
            if jid:
                with db() as conn:
                    conn.execute('UPDATE jobs SET message=?,updated_at=? WHERE id=?',
                                 ('Agent خروجی دوزبانه معتبر نداد؛ تلاش با تولید مستقیم LLM', int(time.time()), jid))

    key = os.getenv('OPENAI_API_KEY')
    if not key:
        raise RuntimeError('برای تولید متن فارسی اعراب‌گذاری‌شده، OPENAI_API_KEY یا Agent سازگار با display_script/tts_script لازم است؛ خروجی بدون اعراب به TTS ارسال نمی‌شود.')
    target_words = req['duration_minutes'] * 130
    section_count = max(6, min(14, round(target_words / 550)))
    display_sections, tts_sections = [], []
    style = format_style_instruction(format_label)
    for index in range(section_count):
        prompt = (
            'You are an expert Iranian Persian podcast writer and Persian phonology editor.\n'
            f'Section {index + 1} of {section_count}. Topic: {req["topic"]}.\n'
            f'Format: {format_label}. Tone: {req["tone"]}. Audience: {req["audience"]}.\n'
            f'Speakers: {"two hosts" if dialogue else "one host"}. Target episode: {req["duration_minutes"]} minutes.\n'
            f'{style}\n'
            'Return ONE valid JSON object with exactly two string fields: display_script and tts_script.\n'
            'Both fields must contain the COMPLETE same section, with identical wording, order, speaker labels, punctuation and sentence boundaries.\n'
            'display_script: ordinary clean Iranian Persian without optional vowel marks.\n'
            'tts_script: write the Persian natively WITH contextual diacritics from the FIRST TOKEN. Do not write unvowelled text and post-process it. Apply accurate fatha (َ), kasra (ِ), damma (ُ), shadda (ّ), sukun (ْ) throughout; tanwin only when grammatically correct. Vowel-mark Persian words comprehensively, especially ambiguous words, ezafe constructions, verb forms, names and words a TTS could misread. Marks must reflect meaning, syntax and natural Iranian pronunciation. No decorative/random marks. Do not mark punctuation. Preserve all words exactly between versions.\n'
            'Do not repeat content, pad with repeated paragraphs, shorten, or restart. Each section adds a distinct new angle. Aim for 500-700 spoken words.\n'
        )
        if index == 0: prompt += 'Start with a strong hook and introduce the topic.\n'
        else: prompt += 'Continue naturally without restarting the introduction.\n'
        if dialogue:
            prompt += 'Use natural two-host dialogue; label turns «مجری اول:» and «مجری دوم:». Diacritize both speakers fully.\n'
        else:
            prompt += 'Single-host narration only; no speaker labels.\n'
        prompt += 'Return JSON only. No markdown fences or extra keys.'
        async with httpx.AsyncClient(timeout=240) as client:
            response = await client.post(
                'https://api.openai.com/v1/chat/completions',
                headers={'Authorization': 'Bearer ' + key},
                json={'model': os.getenv('OPENAI_MODEL', 'gpt-4o-mini'),
                      'messages': [{'role': 'user', 'content': prompt}],
                      'temperature': 0.45, 'max_tokens': 6000,
                      'response_format': {'type': 'json_object'}}
            )
            response.raise_for_status()
            raw = response.json()['choices'][0]['message']['content']
        try:
            section = json.loads(raw)
            display = section['display_script']
            tts = section['tts_script']
            validate_script_pair(display, tts, min_coverage=0.55)
        except Exception as exc:
            raise RuntimeError(f'LLM returned an invalid diacritized Persian section {index + 1}: {exc}') from exc
        display_sections.append(normalize_display_script(display))
        tts_sections.append(normalize_tts_script(tts))
        if jid:
            with db() as conn:
                conn.execute('UPDATE jobs SET progress=?,message=?,updated_at=? WHERE id=?',
                    (5 + int(35 * (index + 1) / section_count), f'در حال نگارش و اعراب‌گذاری بخش {index + 1} از {section_count}', int(time.time()), jid))
    result = {'display_script': '\n\n'.join(display_sections), 'tts_script': '\n\n'.join(tts_sections)}
    validate_script_pair(result['display_script'], result['tts_script'], min_coverage=0.55)
    return result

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
        for chunk in prepare_for_tts(text, max_chunk_chars=900):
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
        data = await synthesize_edge_with_retry(chunk, neural_voice, AUDIO_DIR)
        output.append(data)
        if index < len(segments) - 1:
            await asyncio.sleep(0.7)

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
        scripts = await script_provider(req, jid)
        if not isinstance(scripts, dict) or not scripts.get('display_script') or not scripts.get('tts_script'):
            raise RuntimeError('Paired display_script and tts_script are required')
        display_script = normalize_display_script(scripts['display_script'])
        tts_script = normalize_tts_script(scripts['tts_script'])
        validate_script_pair(display_script, tts_script, min_coverage=0.55)
        target_min = int(req.get('duration_minutes') or 20)
        est = estimate_duration_minutes(tts_script)
        if est < target_min * 0.75:
            raise RuntimeError(f'Generated paired script is too short ({est:.1f} minutes for a {target_min}-minute request); refusing repetitive padding or unvowelled fallback.')
        with db() as c:
            c.execute('UPDATE jobs SET progress=50,message=?,script=?,tts_script=?,updated_at=? WHERE id=?',
                      (f'script ready ~{est:.0f}m; synthesizing audio', display_script, tts_script, int(time.time()), jid))
        if cancelled(jid): return
        audio = await audio_provider(tts_script, req, jid)
        if cancelled(jid): return
        file = AUDIO_DIR / (jid + '.mp3')
        file.write_bytes(audio)
        if req.get('podcast_id') and os.getenv('PODCAST_SERVICE_URL'):
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.patch(
                    os.getenv('PODCAST_SERVICE_URL').rstrip('/') + '/projects/' + req['podcast_id'],
                    json={'status': 'completed', 'script': display_script, 'tts_script': tts_script, 'audio_url': '/generation/jobs/' + jid + '/audio'},
                    headers={'Authorization': req.get('authorization', '')}
                )
                r.raise_for_status()
        req.pop('authorization', None)
        with db() as c:
            c.execute("UPDATE jobs SET status='completed',progress=100,message='پادکست آماده پخش است',audio_file=?,request=?,updated_at=? WHERE id=?",
                      (str(file), json.dumps(req, ensure_ascii=False), int(time.time()), jid))
    except Exception as e:
        req.pop('authorization', None)
        err = str(e)[:1000]
        low = err.lower()
        umsg = 'سرویس صدا موقتاً شلوغ است. چند دقیقه بعد دوباره تلاش کنید.' if ('429' in low or 'شلوغ' in err or 'rate' in low) else 'تولید پادکست ناموفق بود'
        with db() as c:
            c.execute("UPDATE jobs SET status='failed',progress=0,message=?,error=?,request=?,updated_at=? WHERE id=?",
                      (umsg, err, json.dumps(req, ensure_ascii=False), int(time.time()), jid))

app = FastAPI(title='Ava Generation Service', version='1.6')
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

@app.get('/health')
def health():
    return {
        'service': 'generation-service',
        'status': 'ok',
        'version': '1.7',
        'script_provider': ('ava-agent' if (os.getenv('AVA_AGENT_URL') and os.getenv('AVA_AGENT_SERVICE_KEY')) else ('openai-direct' if os.getenv('OPENAI_API_KEY') else 'unavailable')),
        'agent_configured': bool(os.getenv('AVA_AGENT_URL') and os.getenv('AVA_AGENT_SERVICE_KEY')),
        'openai_configured': bool(os.getenv('OPENAI_API_KEY')),
        'audio_provider': 'elevenlabs' if os.getenv('ELEVENLABS_API_KEY') else 'edge_tts_persian_neural',
        'duration_minutes': {'min': 20, 'max': 60},
        'duration_targeting_wpm': 130,
        'tts_requires_contextual_diacritics': True,
        'minimum_diacritic_coverage': 0.55,
        'settings_respected': ['duration', 'format', 'speakers', 'voice_id', 'tone'],
        'persian_normalization': True,
        'native_diacritics': True,
        'paired_scripts': True,
        'tts_retry': True,
    }

@app.get('/readiness')
def readiness():
    agent_ready = bool(os.getenv('AVA_AGENT_URL') and os.getenv('AVA_AGENT_SERVICE_KEY'))
    openai_ready = bool(os.getenv('OPENAI_API_KEY'))
    available = agent_ready or openai_ready
    return {
        'service': 'generation-service',
        'mode': 'full_ai' if available else 'unavailable',
        'basic_generation_available': available,
        'diacritized_script_generation_available': available,
        'fallback_script_is_template': False,
        'missing_optional_configuration': [] if available else ['OPENAI_API_KEY (AI script generation)'],
        'duration_minutes': {'min': 20, 'max': 60},
        'notes': [
            'Persian TTS requires a native diacritized script generated by the LLM.',
            'Unvowelled local templates are never sent to TTS.',
            'Duration shortfalls fail clearly instead of repeating paragraphs.',
        ],
    }

@app.post('/jobs', status_code=201)
async def create_job(body: JobRequest, authorization: str = Header(default='')):
    uid = user_id(authorization)
    jid = str(uuid.uuid4())
    now = int(time.time())
    req = body.model_dump()
    req['authorization'] = authorization
    with db() as c:
        c.execute(
            'INSERT INTO jobs(id,status,progress,message,request,podcast_id,script,audio_file,error,created_at,updated_at,user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (jid, 'queued', 0, 'در صف تولید', json.dumps(req, ensure_ascii=False), body.podcast_id, None, None, None, now, now, uid),
        )
    return {'id': jid, 'status': 'queued', 'progress': 0, 'message': 'در صف تولید', 'podcast_id': body.podcast_id}

@app.get('/jobs/{jid}')
def get_job(jid: str, authorization: str = Header(default='')):
    uid = user_id(authorization)
    with db() as c:
        r = c.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
    if not r or (r['user_id'] and r['user_id'] != uid):
        raise HTTPException(404, 'جاب پیدا نشد')
    return {
        'id': r['id'],
        'status': r['status'],
        'progress': r['progress'],
        'message': r['message'],
        'podcast_id': r['podcast_id'],
        'error': r['error'],
        'script': r['script'],
        'display_script': r['script'],
        'tts_script': r['tts_script'],
        'audio_url': ('/generation/jobs/' + jid + '/audio') if r['audio_file'] else None,
    }

@app.post('/jobs/{jid}/cancel')
def cancel_job(jid: str, authorization: str = Header(default='')):
    uid = user_id(authorization)
    with db() as c:
        r = c.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
        if not r or (r['user_id'] and r['user_id'] != uid):
            raise HTTPException(404, 'جاب پیدا نشد')
        if r['status'] in ('completed', 'failed', 'cancelled'):
            return {'id': jid, 'status': r['status'], 'progress': r['progress'], 'message': r['message']}
        c.execute("UPDATE jobs SET status='cancelled',message='لغو شد',updated_at=? WHERE id=?", (int(time.time()), jid))
    return {'id': jid, 'status': 'cancelled', 'progress': 0, 'message': 'لغو شد'}

@app.get('/jobs/{jid}/audio')
def job_audio(jid: str, authorization: str = Header(default='')):
    uid = user_id(authorization)
    with db() as c:
        r = c.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
    if not r or (r['user_id'] and r['user_id'] != uid):
        raise HTTPException(404, 'جاب پیدا نشد')
    if not r['audio_file'] or not Path(r['audio_file']).exists():
        raise HTTPException(404, 'فایل صوتی پیدا نشد')
    return FileResponse(r['audio_file'], media_type='audio/mpeg', filename='ava-' + jid + '.mp3')
