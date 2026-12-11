import base64,hashlib,hmac,json,os,sqlite3,time,uuid
from pathlib import Path
from fastapi import FastAPI,HTTPException,Header
from pydantic import BaseModel,Field
DB=os.getenv('PODCAST_DB_PATH','/data/ava-podcasts.sqlite3')
SECRET=os.getenv('JWT_SECRET','')
def db():
 Path(DB).parent.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; c.execute('CREATE TABLE IF NOT EXISTS podcasts(id TEXT PRIMARY KEY,user_id TEXT,topic TEXT,title TEXT,duration INTEGER,format TEXT,tone TEXT,audience TEXT,speakers INTEGER,voice_id TEXT,sources TEXT,status TEXT,script TEXT,audio_url TEXT,created_at INTEGER,visibility TEXT NOT NULL DEFAULT \'private\')');
 cols={r['name'] for r in c.execute('PRAGMA table_info(podcasts)').fetchall()};
 if 'visibility' not in cols:c.execute("ALTER TABLE podcasts ADD COLUMN visibility TEXT NOT NULL DEFAULT 'private'");
 return c
def owner(auth):
 if not SECRET: raise HTTPException(503,'JWT_SECRET is not configured')
 try:
  token=auth.removeprefix('Bearer '); h,p,s=token.split('.')
  expected=base64.urlsafe_b64encode(hmac.new(SECRET.encode(),(h+'.'+p).encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
  data=json.loads(base64.urlsafe_b64decode(p+'='*((4-len(p)%4)%4)))
  if not hmac.compare_digest(s,expected) or data.get('exp',0)<=time.time() or not data.get('sub'): raise ValueError()
  return data['sub']
 except Exception: raise HTTPException(401,'توکن نامعتبر یا منقضی شده است')
class Project(BaseModel): topic:str=Field(min_length=2,max_length=1000); duration_minutes:int=Field(ge=20,le=60); format:str='گفت‌وگو'; tone:str='هوشمند و خودمانی'; audience:str='علاقه‌مندان کنجکاو'; speakers:int=Field(default=2,ge=1,le=3); voice_id:str='fa-default'; sources:list[str]=[]; visibility:str=Field(default='private',pattern='^(private|public)
app=FastAPI(title='Ava Podcast Service',version='1.0')
@app.get('/health')
def health():return {'service':'podcast-service','status':'ok'}
@app.post('/projects',status_code=201)
def create(b:Project,authorization:str=Header(default='')):
 pid=str(uuid.uuid4()); now=int(time.time())
 with db() as c:c.execute('INSERT INTO podcasts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(pid,owner(authorization),b.topic,b.topic,b.duration_minutes,b.format,b.tone,b.audience,b.speakers,b.voice_id,json.dumps(b.sources,ensure_ascii=False),'draft',None,None,now,b.visibility))
 return {'id':pid,'title':b.topic,'topic':b.topic,'duration_minutes':b.duration_minutes,'format':b.format,'tone':b.tone,'audience':b.audience,'speakers':b.speakers,'voice_id':b.voice_id,'sources':b.sources,'status':'draft','created_at':now,'visibility':b.visibility}
@app.get('/projects')
def listing(authorization:str=Header(default='')):
 with db() as c:rows=c.execute('SELECT id,title,topic,duration,status,created_at,audio_url,script,visibility FROM podcasts WHERE user_id=? ORDER BY created_at DESC',(owner(authorization),)).fetchall()
 return {'podcasts':[{'id':r['id'],'title':r['title'],'topic':r['topic'],'duration_minutes':r['duration'],'status':r['status'],'created_at':r['created_at'],'audio_url':r['audio_url'].replace('/audio','/audio/public') if r['audio_url'] else None,'script':r['script'],'visibility':r['visibility']} for r in rows]}
@app.get('/public')
def public_listing():
 with db() as c:rows=c.execute("SELECT id,title,topic,duration,status,created_at,audio_url,script,visibility FROM podcasts WHERE visibility='public' AND status='completed' ORDER BY created_at DESC").fetchall()
 return {'podcasts':[{'id':r['id'],'title':r['title'],'topic':r['topic'],'duration_minutes':r['duration'],'status':r['status'],'created_at':r['created_at'],'audio_url':r['audio_url'],'script':r['script'],'visibility':r['visibility']} for r in rows]}
@app.get('/public/{pid}')
def public_get(pid:str):
 with db() as c:r=c.execute("SELECT id,title,topic,duration,status,created_at,audio_url,script,visibility FROM podcasts WHERE id=? AND visibility='public' AND status='completed'",(pid,)).fetchone()
 if not r:raise HTTPException(404,'پادکست عمومی پیدا نشد')
 return dict(r)
@app.get('/projects/{pid}')
def get(pid:str,authorization:str=Header(default='')):
 with db() as c:r=c.execute('SELECT * FROM podcasts WHERE id=? AND user_id=?',(pid,owner(authorization))).fetchone()
 if not r:raise HTTPException(404,'پادکست پیدا نشد')
 return dict(r)
@app.patch('/projects/{pid}')
def patch(pid:str,b:dict,authorization:str=Header(default='')):
 vals={k:v for k,v in b.items() if k in {'title','status','script','audio_url','visibility'}}
 if 'visibility' in vals and vals['visibility'] not in {'private','public'}:raise HTTPException(400,'visibility must be private or public')
 if not vals:raise HTTPException(400,'فیلد قابل ویرایشی ارسال نشده')
 with db() as c:c.execute('UPDATE podcasts SET '+','.join(k+'=?' for k in vals)+' WHERE id=? AND user_id=?',(*vals.values(),pid,owner(authorization)))
 return get(pid,authorization)
@app.delete('/projects/{pid}',status_code=204)
def delete(pid:str,authorization:str=Header(default='')):
 with db() as c:cur=c.execute('DELETE FROM podcasts WHERE id=? AND user_id=?',(pid,owner(authorization)))
 if not cur.rowcount:raise HTTPException(404,'پادکست پیدا نشد')
@app.get('/contract')
def contract():return {'service':'podcasts','implemented':['POST /projects','GET /projects','GET /projects/{id}','PATCH /projects/{id}','DELETE /projects/{id}','GET /public','PATCH visibility'],'status':'implemented'}
)
app=FastAPI(title='Ava Podcast Service',version='1.0')
@app.get('/health')
def health():return {'service':'podcast-service','status':'ok'}
@app.post('/projects',status_code=201)
def create(b:Project,authorization:str=Header(default='')):
 pid=str(uuid.uuid4()); now=int(time.time())
 with db() as c:c.execute('INSERT INTO podcasts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(pid,owner(authorization),b.topic,b.topic,b.duration_minutes,b.format,b.tone,b.audience,b.speakers,b.voice_id,json.dumps(b.sources,ensure_ascii=False),'draft',None,None,now))
 return {'id':pid,'title':b.topic,'topic':b.topic,'duration_minutes':b.duration_minutes,'format':b.format,'tone':b.tone,'audience':b.audience,'speakers':b.speakers,'voice_id':b.voice_id,'sources':b.sources,'status':'draft','created_at':now}
@app.get('/projects')
def listing(authorization:str=Header(default='')):
 with db() as c:rows=c.execute('SELECT id,title,topic,duration,status,created_at,audio_url,script FROM podcasts WHERE user_id=? ORDER BY created_at DESC',(owner(authorization),)).fetchall()
 return {'podcasts':[{'id':r['id'],'title':r['title'],'topic':r['topic'],'duration_minutes':r['duration'],'status':r['status'],'created_at':r['created_at'],'audio_url':r['audio_url'],'script':r['script']} for r in rows]}
@app.get('/projects/{pid}')
def get(pid:str,authorization:str=Header(default='')):
 with db() as c:r=c.execute('SELECT * FROM podcasts WHERE id=? AND user_id=?',(pid,owner(authorization))).fetchone()
 if not r:raise HTTPException(404,'پادکست پیدا نشد')
 return dict(r)
@app.patch('/projects/{pid}')
def patch(pid:str,b:dict,authorization:str=Header(default='')):
 vals={k:v for k,v in b.items() if k in {'title','status','script','audio_url'}}
 if not vals:raise HTTPException(400,'فیلد قابل ویرایشی ارسال نشده')
 with db() as c:c.execute('UPDATE podcasts SET '+','.join(k+'=?' for k in vals)+' WHERE id=? AND user_id=?',(*vals.values(),pid,owner(authorization)))
 return get(pid,authorization)
@app.delete('/projects/{pid}',status_code=204)
def delete(pid:str,authorization:str=Header(default='')):
 with db() as c:cur=c.execute('DELETE FROM podcasts WHERE id=? AND user_id=?',(pid,owner(authorization)))
 if not cur.rowcount:raise HTTPException(404,'پادکست پیدا نشد')
@app.get('/contract')
def contract():return {'service':'podcasts','implemented':['POST /projects','GET /projects','GET /projects/{id}','PATCH /projects/{id}','DELETE /projects/{id}'],'status':'implemented'}
