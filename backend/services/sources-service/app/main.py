import os,sqlite3,time,uuid
from pathlib import Path
from fastapi import FastAPI,HTTPException
from pydantic import BaseModel
DB=os.getenv('SOURCES_DB_PATH','/data/ava-sources.sqlite3')
def db():
 Path(DB).parent.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; c.execute('CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,podcast_id TEXT,title TEXT,url TEXT,text TEXT,created_at INTEGER)'); return c
class Source(BaseModel):podcast_id:str|None=None;title:str|None=None;url:str|None=None;text:str|None=None
app=FastAPI(title='Ava Sources Service',version='1.0')
@app.get('/health')
def health():return {'service':'sources-service','status':'ok'}
@app.post('/sources',status_code=201)
def add(b:Source):
 if not b.url and not b.text:raise HTTPException(422,'لینک یا متن منبع لازم است')
 sid=str(uuid.uuid4());now=int(time.time());title=b.title or b.url or (b.text or '')[:80]
 with db() as c:c.execute('INSERT INTO sources VALUES(?,?,?,?,?,?)',(sid,b.podcast_id,title,b.url,b.text,now))
 return {'id':sid,'podcast_id':b.podcast_id,'title':title,'url':b.url,'text':b.text,'created_at':now}
@app.get('/sources')
def listing(podcast_id:str|None=None):
 with db() as c:rows=c.execute('SELECT * FROM sources WHERE (? IS NULL OR podcast_id=?) ORDER BY created_at DESC',(podcast_id,podcast_id)).fetchall()
 return {'sources':[dict(r) for r in rows]}
@app.get('/sources/{sid}')
def get(sid:str):
 with db() as c:r=c.execute('SELECT * FROM sources WHERE id=?',(sid,)).fetchone()
 if not r:raise HTTPException(404,'منبع پیدا نشد')
 return dict(r)
@app.delete('/sources/{sid}',status_code=204)
def delete(sid:str):
 with db() as c:cur=c.execute('DELETE FROM sources WHERE id=?',(sid,))
 if not cur.rowcount:raise HTTPException(404,'منبع پیدا نشد')
@app.get('/contract')
def contract():return {'service':'sources','implemented':['POST /sources','GET /sources','GET /sources/{source_id}','DELETE /sources/{source_id}'],'status':'implemented'}
