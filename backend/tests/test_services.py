import os
from pathlib import Path
os.environ['AUTH_DB_PATH']='/tmp/ava-test-auth.sqlite3';os.environ['PODCAST_DB_PATH']='/tmp/ava-test-podcasts.sqlite3';os.environ['SOURCES_DB_PATH']='/tmp/ava-test-sources.sqlite3';os.environ['GENERATION_DB_PATH']='/tmp/ava-test-jobs.sqlite3';os.environ['AUDIO_STORAGE_DIR']='/tmp/ava-test-audio'
from fastapi.testclient import TestClient
from backend.services.auth_service.app.main import app as auth
from backend.services.podcast_service.app.main import app as podcasts
from backend.services.sources_service.app.main import app as sources
from backend.services.voices_service.app.main import app as voices
from backend.services.generation_service.app.main import app as generation
def test_auth_register_login_me():
 c=TestClient(auth);r=c.post('/register',json={'email':'ava-test@example.com','password':'password-1234'});assert r.status_code==201
 t=r.json()['access_token'];assert c.get('/me',headers={'Authorization':'Bearer '+t}).status_code==200
 assert c.post('/login',json={'email':'ava-test@example.com','password':'password-1234'}).status_code==200
def test_podcast_create_list_read_delete():
 c=TestClient(podcasts);r=c.post('/projects',json={'topic':'فلسفه آزادی','duration_minutes':30});assert r.status_code==201
 pid=r.json()['id'];assert c.get('/projects/'+pid).status_code==200;assert len(c.get('/projects').json()['podcasts'])>0;assert c.delete('/projects/'+pid).status_code==204
def test_sources_and_voice_catalog():
 c=TestClient(sources);r=c.post('/sources',json={'text':'یک منبع متنی'});assert r.status_code==201;assert len(c.get('/sources').json()['sources'])>0;assert len(TestClient(voices).get('/catalog').json()['voices'])>=1
def test_generation_job_validation_and_status():
 c=TestClient(generation);r=c.post('/jobs',json={'topic':'پادکست فارسی','duration_minutes':30});assert r.status_code==202
 assert c.get('/jobs/'+r.json()['id']).status_code==200;assert c.get('/jobs/missing').status_code==404;assert c.post('/jobs',json={'topic':'x','duration_minutes':3}).status_code==422
