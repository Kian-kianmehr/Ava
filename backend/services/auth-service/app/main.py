import base64, hashlib, hmac, json, os, sqlite3, time, uuid
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel, Field, EmailStr
DB=os.getenv('AUTH_DB_PATH','/data/ava-auth.sqlite3'); SECRET=os.getenv('JWT_SECRET','change-me-in-production')
def db():
 Path(DB).parent.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; c.execute('CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password_hash TEXT,created_at INTEGER)'); return c
def b64(x): return base64.urlsafe_b64encode(x).rstrip(b'=').decode()
def make_token(u):
 h=b64(b'{"alg":"HS256","typ":"JWT"}'); p=b64(json.dumps({'sub':u['id'],'email':u['email'],'exp':int(time.time())+86400}).encode()); s=b64(hmac.new(SECRET.encode(),(h+'.'+p).encode(),hashlib.sha256).digest()); return h+'.'+p+'.'+s
class Credentials(BaseModel): email:EmailStr; password:str=Field(min_length=8,max_length=128)
app=FastAPI(title='Ava Auth Service',version='1.0')
@app.get('/health')
def health(): return {'service':'auth-service','status':'ok'}
@app.post('/register',status_code=201)
def register(b:Credentials):
 salt=os.urandom(16); hashed=base64.b64encode(salt+hashlib.scrypt(b.password.encode(),salt=salt,n=16384,r=8,p=1)).decode(); uid=str(uuid.uuid4())
 try:
  with db() as c:c.execute('INSERT INTO users VALUES(?,?,?,?)',(uid,b.email.lower(),hashed,int(time.time())))
 except sqlite3.IntegrityError: raise HTTPException(409,'این ایمیل قبلاً ثبت شده است')
 u={'id':uid,'email':b.email.lower()}; return {'access_token':make_token(u),'token_type':'bearer','user':u}
@app.post('/login')
def login(b:Credentials):
 with db() as c:r=c.execute('SELECT * FROM users WHERE email=?',(b.email.lower(),)).fetchone()
 if not r: raise HTTPException(401,'ایمیل یا رمز عبور اشتباه است')
 stored=base64.b64decode(r['password_hash']); check=hashlib.scrypt(b.password.encode(),salt=stored[:16],n=16384,r=8,p=1)
 if not hmac.compare_digest(stored[16:],check): raise HTTPException(401,'ایمیل یا رمز عبور اشتباه است')
 u={'id':r['id'],'email':r['email']}; return {'access_token':make_token(u),'token_type':'bearer','user':u}
@app.get('/me')
def me(authorization:str=Header(default='')):
 try:
  h,p,s=authorization.removeprefix('Bearer ').split('.'); expected=b64(hmac.new(SECRET.encode(),(h+'.'+p).encode(),hashlib.sha256).digest()); data=json.loads(base64.urlsafe_b64decode(p+'='*((4-len(p)%4)%4)))
  if not hmac.compare_digest(s,expected) or data['exp']<time.time(): raise ValueError()
 except Exception: raise HTTPException(401,'توکن نامعتبر یا منقضی شده است')
 with db() as c:r=c.execute('SELECT id,email FROM users WHERE id=?',(data['sub'],)).fetchone()
 if not r: raise HTTPException(401,'کاربر پیدا نشد')
 return dict(r)
@app.get('/contract')
def contract():return {'service':'auth','implemented':['POST /register','POST /login','GET /me'],'status':'implemented'}
