import base64, hashlib, hmac, json, os, sqlite3, time, uuid
import urllib.request, urllib.error
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel

DB=os.getenv('SOURCES_DB_PATH','/data/ava-sources.sqlite3')
SECRET=os.getenv('JWT_SECRET','')
def user_id(auth):
    if not SECRET:
        return auth_service_user_id(auth)
    try:
        token=auth.removeprefix('Bearer ')
        h,p,s=token.split('.')
        expected=base64.urlsafe_b64encode(hmac.new(SECRET.encode(),(h+'.'+p).encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
        data=json.loads(base64.urlsafe_b64decode(p+'='*((4-len(p)%4)%4)))
        if not hmac.compare_digest(s,expected) or data.get('exp',0)<=time.time() or not data.get('sub'): raise ValueError()
        return data['sub']
    except Exception: raise HTTPException(401,'توکن نامعتبر یا منقضی شده است')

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

def db():
    Path(DB).parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
    c.execute('CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,podcast_id TEXT,title TEXT,url TEXT,text TEXT,created_at INTEGER)')
    cols={r[1] for r in c.execute('PRAGMA table_info(sources)')}
    if 'user_id' not in cols: c.execute("ALTER TABLE sources ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")
    return c
class Source(BaseModel):
    podcast_id:str|None=None;title:str|None=None;url:str|None=None;text:str|None=None
app=FastAPI(title='Ava Sources Service',version='1.1')
@app.get('/health')
def health(): return {'service':'sources-service','status':'ok'}
@app.post('/sources',status_code=201)
def add(b:Source,authorization:str=Header(default='')):
    uid=user_id(authorization)
    if not b.url and not b.text: raise HTTPException(422,'لینک یا متن منبع لازم است')
    sid=str(uuid.uuid4());now=int(time.time());title=b.title or b.url or (b.text or '')[:80]
    with db() as c:c.execute('INSERT INTO sources VALUES(?,?,?,?,?,?,?)',(sid,uid,b.podcast_id,title,b.url,b.text,now))
    return {'id':sid,'podcast_id':b.podcast_id,'title':title,'url':b.url,'text':b.text,'created_at':now}
@app.get('/sources')
def listing(podcast_id:str|None=None,authorization:str=Header(default='')):
    uid=user_id(authorization)
    with db() as c:rows=c.execute('SELECT * FROM sources WHERE user_id=? AND (? IS NULL OR podcast_id=?) ORDER BY created_at DESC',(uid,podcast_id,podcast_id)).fetchall()
    return {'sources':[dict(r) for r in rows]}
@app.get('/sources/{sid}')
def get(sid:str,authorization:str=Header(default='')):
    uid=user_id(authorization)
    with db() as c:r=c.execute('SELECT * FROM sources WHERE id=? AND user_id=?',(sid,uid)).fetchone()
    if not r:raise HTTPException(404,'منبع پیدا نشد')
    return dict(r)
@app.delete('/sources/{sid}',status_code=204)
def delete(sid:str,authorization:str=Header(default='')):
    uid=user_id(authorization)
    with db() as c:cur=c.execute('DELETE FROM sources WHERE id=? AND user_id=?',(sid,uid))
    if not cur.rowcount:raise HTTPException(404,'منبع پیدا نشد')
@app.get('/contract')
def contract():return {'service':'sources','implemented':['POST /sources','GET /sources','GET /sources/{source_id}','DELETE /sources/{source_id}'],'status':'authenticated'}
