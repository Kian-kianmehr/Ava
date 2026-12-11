import os,importlib.util,uuid
from pathlib import Path
from fastapi.testclient import TestClient
os.environ['JWT_SECRET']='ava-ci-test-secret'\nos.environ['AUTH_DB_PATH']='/tmp/ava-test-auth.sqlite3';os.environ['PODCAST_DB_PATH']='/tmp/ava-test-podcasts.sqlite3';os.environ['SOURCES_DB_PATH']='/tmp/ava-test-sources.sqlite3';os.environ['GENERATION_DB_PATH']='/tmp/ava-test-jobs.sqlite3';os.environ['AUDIO_STORAGE_DIR']='/tmp/ava-test-audio';os.environ.pop('OPENAI_API_KEY',None);os.environ.pop('ELEVENLABS_API_KEY',None)
def load_app(name,path):
 spec=importlib.util.spec_from_file_location(name,Path(__file__).resolve().parents[1]/path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
auth=load_app('ava_auth','services/auth-service/app/main.py');podcasts=load_app('ava_podcasts','services/podcast-service/app/main.py');sources=load_app('ava_sources','services/sources-service/app/main.py');voices=load_app('ava_voices','services/voices-service/app/main.py');generation=load_app('ava_generation','services/generation-service/app/main.py')
def auth_headers():\n c=TestClient(auth.app);r=c.post('/register',json={'email':f'{uuid.uuid4()}@example.com','password':'password-1234'});assert r.status_code==201\n return {'Authorization':'Bearer '+r.json()['access_token']}\ndef test_auth_register_login_me():
 c=TestClient(auth.app);r=c.post('/register',json={'email':'ava-test@example.com','password':'password-1234'});assert r.status_code==201
 t=r.json()['access_token'];assert c.get('/me',headers={'Authorization':'Bearer '+t}).status_code==200
 assert c.post('/login',json={'email':'ava-test@example.com','password':'password-1234'}).status_code==200
def test_podcast_create_list_read_delete():
 c=TestClient(podcasts.app);r=c.post('/projects',json={'topic':'فلسفه آزادی','duration_minutes':30});assert r.status_code==201
 pid=r.json()['id'];assert c.get('/projects/'+pid).status_code==200;assert len(c.get('/projects').json()['podcasts'])>0;assert c.delete('/projects/'+pid).status_code==204
def test_sources_and_voice_catalog():
 c=TestClient(sources.app);headers=auth_headers();assert c.post('/sources',json={'text':'یک منبع متنی'}).status_code==401; r=c.post('/sources',json={'text':'یک منبع متنی'},headers=headers);assert r.status_code==201;assert len(c.get('/sources',headers=headers).json()['sources'])>0;assert len(TestClient(voices.app).get('/catalog').json()['voices'])>=1
def test_generation_job_validation_and_status():
 c=TestClient(generation.app);r=c.post('/jobs',json={'topic':'پادکست فارسی','duration_minutes':30});assert r.status_code==202
 assert c.get('/jobs/'+r.json()['id']).status_code==200;assert c.get('/jobs/missing').status_code==404;assert c.post('/jobs',json={'topic':'x','duration_minutes':3}).status_code==422
