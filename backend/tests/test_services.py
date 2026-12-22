import os,importlib.util,uuid,hashlib,time,re,json
from pathlib import Path
from fastapi.testclient import TestClient
os.environ['JWT_SECRET']='ava-ci-test-secret';os.environ['SMTP_HOST']='test.local';os.environ['SMTP_PORT']='587';os.environ['SMTP_USER']='ava-ci-test';os.environ['SMTP_PASSWORD']='test-only';os.environ['SMTP_FROM']='noreply@ava.test'
os.environ['AUTH_DB_PATH']='/tmp/ava-test-auth.sqlite3';os.environ['PODCAST_DB_PATH']='/tmp/ava-test-podcasts.sqlite3';os.environ['SOURCES_DB_PATH']='/tmp/ava-test-sources.sqlite3';os.environ['GENERATION_DB_PATH']='/tmp/ava-test-jobs.sqlite3';os.environ['AUDIO_STORAGE_DIR']='/tmp/ava-test-audio';os.environ.pop('OPENAI_API_KEY',None);os.environ.pop('ELEVENLABS_API_KEY',None)
def load_app(name,path):
 spec=importlib.util.spec_from_file_location(name,Path(__file__).resolve().parents[1]/path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
auth=load_app('ava_auth','services/auth-service/app/main.py');auth.send_email=lambda *args: True;podcasts=load_app('ava_podcasts','services/podcast-service/app/main.py');sources=load_app('ava_sources','services/sources-service/app/main.py');voices=load_app('ava_voices','services/voices-service/app/main.py');generation=load_app('ava_generation','services/generation-service/app/main.py')
def register_and_verify(c,email):
 r=c.post('/register',json={'email':email,'password':'password-1234'});assert r.status_code==201
 with auth.db() as conn:uid=conn.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()['id']
 token='test-email-verification-token';digest=hashlib.sha256(token.encode()).hexdigest()
 with auth.db() as conn:conn.execute('INSERT INTO email_verifications VALUES(?,?,?)',(digest,uid,int(time.time())+600))
 assert c.post('/verify-email',json={'token':token}).status_code==200
 return c.post('/login',json={'email':email,'password':'password-1234'})
def auth_headers():
 c=TestClient(auth.app);r=register_and_verify(c,f'{uuid.uuid4()}@example.com');assert r.status_code==200
 return {'Authorization':'Bearer '+r.json()['access_token']}
class FakeAuthResponse:
 def __init__(self,body):self.body=body
 def __enter__(self):return self
 def __exit__(self,*args):return None
 def read(self):return json.dumps(self.body).encode()
def fake_auth_service(request,timeout=12):
 return FakeAuthResponse({'id':'verified-user-from-auth-service'})

def test_auth_register_login_me():
 c=TestClient(auth.app);email=f'{uuid.uuid4()}@example.com'
 r=c.post('/register',json={'email':email,'password':'password-1234'});assert r.status_code==201
 assert c.post('/login',json={'email':email,'password':'password-1234'}).status_code==403
 with auth.db() as conn:uid=conn.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()['id']
 token='test-email-verification-token';digest=hashlib.sha256(token.encode()).hexdigest()
 with auth.db() as conn:conn.execute('INSERT INTO email_verifications VALUES(?,?,?)',(digest,uid,int(time.time())+600))
 assert c.post('/verify-email',json={'token':token}).status_code==200
 login=c.post('/login',json={'email':email,'password':'password-1234'});assert login.status_code==200
 assert c.get('/me',headers={'Authorization':'Bearer '+login.json()['access_token']}).status_code==200
def test_podcast_create_list_read_delete(monkeypatch):
 c=TestClient(podcasts.app);headers=auth_headers()
 monkeypatch.setattr(podcasts.urllib.request,'urlopen',fake_auth_service)
 monkeypatch.setattr(podcasts,'SECRET','deliberately-different-service-secret')
 assert c.post('/projects',json={'topic':'فلسفه آزادی','duration_minutes':30}).status_code==401
 r=c.post('/projects',json={'topic':'فلسفه آزادی','duration_minutes':30},headers=headers);assert r.status_code==201
 pid=r.json()['id'];assert c.get('/projects/'+pid,headers=headers).status_code==200
 assert len(c.get('/projects',headers=headers).json()['podcasts'])>0
 assert c.delete('/projects/'+pid,headers=headers).status_code==204
def test_sources_and_voice_catalog():
 c=TestClient(sources.app);headers=auth_headers()
 assert c.post('/sources',json={'text':'یک منبع متنی'}).status_code==401
 r=c.post('/sources',json={'text':'یک منبع متنی'},headers=headers);assert r.status_code==201
 assert len(c.get('/sources',headers=headers).json()['sources'])>0
 assert len(TestClient(voices.app).get('/catalog').json()['voices'])>=1
def test_generation_job_validation_and_status(monkeypatch):
 monkeypatch.setattr(generation.urllib.request,'urlopen',fake_auth_service)
 monkeypatch.setattr(generation,'SECRET','deliberately-different-service-secret')
 async def no_op(jid, authorization=""):
  return None
 monkeypatch.setattr(generation,'process_job',no_op)
 c=TestClient(generation.app);headers=auth_headers()
 assert c.post('/jobs',json={'topic':'پادکست فارسی','duration_minutes':30}).status_code==401
 r=c.post('/jobs',json={'topic':'پادکست فارسی','duration_minutes':30},headers=headers);assert r.status_code==200
 assert c.get('/jobs/'+r.json()['id'],headers=headers).status_code==200
 assert c.get('/jobs/missing',headers=headers).status_code==404
 assert c.post('/jobs',json={'topic':'x','duration_minutes':3},headers=headers).status_code==422

def test_podcast_visibility_public_feed_and_private_owner(monkeypatch):
 c=TestClient(podcasts.app);headers=auth_headers()
 monkeypatch.setattr(podcasts.urllib.request,'urlopen',fake_auth_service)
 monkeypatch.setattr(podcasts,'SECRET','deliberately-different-service-secret')
 private=c.post('/projects',json={'topic':'پادکست خصوصی','duration_minutes':20},headers=headers)
 public=c.post('/projects',json={'topic':'پادکست عمومی','duration_minutes':25,'visibility':'public'},headers=headers)
 assert private.status_code==201 and private.json()['visibility']=='private'
 assert public.status_code==201 and public.json()['visibility']=='public'
 public_id=public.json()['id']
 c.patch('/projects/'+public_id,json={'status':'completed','script':'متن اپیزود','tts_script':'مَتنِ اِعراب‌گُذاری‌شُدِهٔ اَپیزود','audio_url':'/generation/jobs/test/audio'},headers=headers)
 with podcasts.db() as conn:
  saved=conn.execute('SELECT script,tts_script FROM podcasts WHERE id=?',(public_id,)).fetchone()
  assert saved['script']=='متن اپیزود'
  assert saved['tts_script']=='مَتنِ اِعراب‌گُذاری‌شُدِهٔ اَپیزود'
 feed=c.get('/public').json()['podcasts']
 assert any(item['id']==public_id for item in feed)
 assert all(item['id']!=private.json()['id'] for item in feed)
 assert all('tts_script' not in item for item in feed)
 assert c.get('/public/'+public_id).status_code==200
 assert c.get('/public/'+private.json()['id']).status_code==404


def test_password_reset_flow():
 c=TestClient(auth.app);email=f'{uuid.uuid4()}@example.com'
 r=c.post('/register',json={'email':email,'password':'password-1234'});assert r.status_code==201
 with auth.db() as conn:uid=conn.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()['id']
 token='test-verification-token';digest=hashlib.sha256(token.encode()).hexdigest()
 with auth.db() as conn:conn.execute('INSERT INTO email_verifications VALUES(?,?,?)',(digest,uid,int(time.time())+600))
 assert c.post('/verify-email',json={'token':token}).status_code==200
 sent=[];auth.send_email=lambda *args:sent.append(args) or True
 assert c.post('/forgot-password',json={'email':email}).status_code==200
 assert sent and sent[-1][0]==email
 reset_token=re.search(r'token=([A-Za-z0-9_-]+)',sent[-1][2]).group(1)
 assert c.post('/reset-password',json={'token':reset_token,'password':'new-password-123'}).status_code==200
 assert c.post('/login',json={'email':email,'password':'password-1234'}).status_code==401
 assert c.post('/login',json={'email':email,'password':'new-password-123'}).status_code==200


def test_registration_fails_closed_when_email_delivery_is_unavailable(monkeypatch):
 c=TestClient(auth.app);email=f'{uuid.uuid4()}@example.com'
 for key in ('SMTP_HOST','SMTP_FROM','SMTP_USER','SMTP_PASSWORD'):monkeypatch.delenv(key,raising=False)
 monkeypatch.setattr(auth,'send_email',lambda *args:False)
 r=c.post('/register',json={'email':email,'password':'password-1234'});assert r.status_code==503
 assert 'SMTP' in r.json()['detail'] or 'ایمیل' in r.json()['detail']
 login=c.post('/login',json={'email':email,'password':'password-1234'});assert login.status_code==401
 with auth.db() as conn:assert conn.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone() is None


def test_generation_readiness_truthfully_reports_demo_fallback(monkeypatch):
 for key in ('AVA_AGENT_URL','AVA_AGENT_SERVICE_KEY','OPENAI_API_KEY','XAI_API_KEY','TAVILY_API_KEY','ELEVENLABS_API_KEY','ELEVENLABS_VOICE_ID','ELEVENLABS_MALE_VOICE_ID'):
  monkeypatch.delenv(key,raising=False)
 monkeypatch.setenv('AVA_ALLOW_TEMPLATE_FALLBACK','false')
 c=TestClient(generation.app)
 health=c.get('/health').json()
 ready=c.get('/readiness').json()
 assert health['script_provider']=='local_template'
 assert ready['mode']=='free_fallback'
 assert ready['status']=='degraded'
 assert ready['basic_generation_available'] is False
 assert ready['free_generation_available'] is False
 assert health['template_fallback_enabled'] is False
 assert ready['fallback_script_is_template'] is True
 assert 'OPENAI_API_KEY' in ready['missing_optional_configuration']
 assert any('template' in note.lower() for note in ready['notes'])


def test_generation_quality_gate_rejects_short_and_template_scripts():
    short = "این یک متن کوتاه برای آزمایش کیفیت تولید پادکست است. " * 20
    assert any("script too short" in issue for issue in generation.validate_generated_script(short, 20))
    filler = ("در بخش شروع می‌خواهیم موضوع را یک لایه عمیق‌تر ببینیم. "
              "نکته کلیدی در این بخش این است که ادعا را به مشاهده قابل‌بررسی وصل کنیم. "
              "برای این بخش، یک مثال کافی نیست؛ باید ببینیم مثال نقض چه می‌گوید. "
              "از زاویه این بخش حرف می‌زنیم تا از تکرار کلی‌گویی فاصله بگیریم. ") * 400
    issues = generation.validate_generated_script(filler, 20)
    assert "template-style filler detected" in issues
    assert "repeated sentences detected" in issues
