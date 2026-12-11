import base64, hashlib, hmac, json, os, sqlite3, time, uuid, secrets, smtplib, urllib.request, urllib.parse
from pathlib import Path
from email.message import EmailMessage
from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel, Field, EmailStr
DB=os.getenv('AUTH_DB_PATH','/data/ava-auth.sqlite3'); SECRET=os.getenv('JWT_SECRET','change-me-in-production')
GOOGLE_CLIENT_ID=os.getenv('GOOGLE_CLIENT_ID','')
def db():
 Path(DB).parent.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
 c.execute('CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password_hash TEXT,created_at INTEGER)')
 try:c.execute('ALTER TABLE users ADD COLUMN full_name TEXT')
 except sqlite3.OperationalError:pass
 c.execute('CREATE TABLE IF NOT EXISTS password_resets(token_hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,expires_at INTEGER NOT NULL)')
 return c
def b64(x): return base64.urlsafe_b64encode(x).rstrip(b'=').decode()
def make_token(u):
 h=b64(b'{"alg":"HS256","typ":"JWT"}'); p=b64(json.dumps({'sub':u['id'],'email':u['email'],'exp':int(time.time())+86400}).encode()); s=b64(hmac.new(SECRET.encode(),(h+'.'+p).encode(),hashlib.sha256).digest()); return h+'.'+p+'.'+s
def hash_password(password):
 salt=os.urandom(16);return base64.b64encode(salt+hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=1)).decode()
def user_response(uid,email,name=''):
 return {'id':uid,'email':email,'full_name':name or ''}
class Credentials(BaseModel):
 email:EmailStr; password:str=Field(min_length=8,max_length=128); full_name:str=Field(default='',max_length=120)
class GoogleCredential(BaseModel): credential:str
class ResetRequest(BaseModel): email:EmailStr
class ResetPassword(BaseModel): token:str; password:str=Field(min_length=8,max_length=128)
app=FastAPI(title='Ava Auth Service',version='1.1')
@app.get('/health')
def health():return {'service':'auth-service','status':'ok'}
@app.post('/register',status_code=201)
def register(b:Credentials):
 uid=str(uuid.uuid4());email=b.email.lower()
 try:
  with db() as c:c.execute('INSERT INTO users(id,email,password_hash,created_at,full_name) VALUES(?,?,?,?,?)',(uid,email,hash_password(b.password),int(time.time()),b.full_name.strip()))
 except sqlite3.IntegrityError:raise HTTPException(409,'این ایمیل قبلاً ثبت شده است')
 u=user_response(uid,email,b.full_name.strip());return {'access_token':make_token(u),'token_type':'bearer','user':u}
@app.post('/login')
def login(b:Credentials):
 with db() as c:r=c.execute('SELECT * FROM users WHERE email=?',(b.email.lower(),)).fetchone()
 if not r or not r['password_hash']:raise HTTPException(401,'ایمیل یا رمز عبور اشتباه است')
 stored=base64.b64decode(r['password_hash']);check=hashlib.scrypt(b.password.encode(),salt=stored[:16],n=16384,r=8,p=1)
 if not hmac.compare_digest(stored[16:],check):raise HTTPException(401,'ایمیل یا رمز عبور اشتباه است')
 u=user_response(r['id'],r['email'],r['full_name']);return {'access_token':make_token(u),'token_type':'bearer','user':u}
@app.post('/google')
def google_login(b:GoogleCredential):
 if not GOOGLE_CLIENT_ID:raise HTTPException(503,'ورود گوگل هنوز در سرور پیکربندی نشده است')
 try:
  url='https://oauth2.googleapis.com/tokeninfo?id_token='+urllib.parse.quote(b.credential)
  with urllib.request.urlopen(url,timeout=8) as response:claims=json.loads(response.read())
 except Exception:raise HTTPException(401,'اعتبارسنجی حساب گوگل ناموفق بود')
 if claims.get('aud')!=GOOGLE_CLIENT_ID or claims.get('iss') not in ('accounts.google.com','https://accounts.google.com') or claims.get('email_verified')!='true':raise HTTPException(401,'هویت گوگل معتبر یا تأییدشده نیست')
 email=claims.get('email','').lower();name=claims.get('name','')[:120]
 if not email:raise HTTPException(401,'ایمیل تأییدشده از گوگل دریافت نشد')
 with db() as c:
  r=c.execute('SELECT id,email,full_name FROM users WHERE email=?',(email,)).fetchone()
  if r:uid=r['id'];name=r['full_name'] or name
  else:
   uid=str(uuid.uuid4());c.execute('INSERT INTO users(id,email,password_hash,created_at,full_name) VALUES(?,?,?,?,?)',(uid,email,None,int(time.time()),name))
 u=user_response(uid,email,name);return {'access_token':make_token(u),'token_type':'bearer','user':u}
def send_reset(email,token):
 host=os.getenv('SMTP_HOST');sender=os.getenv('SMTP_FROM');user=os.getenv('SMTP_USER');password=os.getenv('SMTP_PASSWORD')
 if not all((host,sender,user,password)):return False
 link=os.getenv('FRONTEND_URL','https://ava-podcast-maker.onrender.com')+'/reset-password?token='+token
 msg=EmailMessage();msg['Subject']='بازیابی رمز عبور آوا';msg['From']=sender;msg['To']=email
 msg.set_content('برای تغییر رمز عبور حساب آوا از لینک زیر استفاده کنید. این لینک تا ۳۰ دقیقه معتبر است:\n'+link+'\nاگر این درخواست را ثبت نکرده‌اید، این ایمیل را نادیده بگیرید.')
 try:
  with smtplib.SMTP(host,int(os.getenv('SMTP_PORT','587')),timeout=10) as server:server.starttls();server.login(user,password);server.send_message(msg)
  return True
 except Exception:return False
@app.post('/forgot-password')
def forgot(b:ResetRequest):
 with db() as c:r=c.execute('SELECT id FROM users WHERE email=?',(b.email.lower(),)).fetchone()
 if r:
  raw=secrets.token_urlsafe(32);digest=hashlib.sha256(raw.encode()).hexdigest()
  with db() as c:c.execute('INSERT INTO password_resets VALUES(?,?,?)',(digest,r['id'],int(time.time())+1800))
  send_reset(b.email.lower(),raw)
 return {'message':'اگر این ایمیل در آوا ثبت شده باشد، لینک بازیابی ارسال می‌شود.'}
@app.post('/reset-password')
def reset_password(b:ResetPassword):
 digest=hashlib.sha256(b.token.encode()).hexdigest()
 with db() as c:
  r=c.execute('SELECT user_id,expires_at FROM password_resets WHERE token_hash=?',(digest,)).fetchone()
  if not r or r['expires_at']<int(time.time()):raise HTTPException(400,'لینک بازیابی نامعتبر یا منقضی شده است')
  c.execute('UPDATE users SET password_hash=? WHERE id=?',(hash_password(b.password),r['user_id']))
  c.execute('DELETE FROM password_resets WHERE user_id=?',(r['user_id'],))
 return {'message':'رمز عبور با موفقیت تغییر کرد'}
@app.get('/me')
def me(authorization:str=Header(default='')):
 try:
  h,p,s=authorization.removeprefix('Bearer ').split('.');expected=b64(hmac.new(SECRET.encode(),(h+'.'+p).encode(),hashlib.sha256).digest());data=json.loads(base64.urlsafe_b64decode(p+'='*((4-len(p)%4)%4)))
  if not hmac.compare_digest(s,expected) or data['exp']<time.time():raise ValueError()
 except Exception:raise HTTPException(401,'توکن نامعتبر یا منقضی شده است')
 with db() as c:r=c.execute('SELECT id,email,full_name FROM users WHERE id=?',(data['sub'],)).fetchone()
 if not r:raise HTTPException(401,'کاربر پیدا نشد')
 return user_response(r['id'],r['email'],r['full_name'])
@app.get('/contract')
def contract():return {'service':'auth','implemented':['POST /register','POST /login','POST /google','POST /forgot-password','POST /reset-password','GET /me'],'status':'implemented'}
