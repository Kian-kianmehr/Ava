import base64, hashlib, hmac, json, os, sqlite3, time, uuid, secrets, smtplib, urllib.request, urllib.parse, urllib.error, logging
from pathlib import Path
logger = logging.getLogger("ava.auth.email")
from email.message import EmailMessage
from fastapi import FastAPI, HTTPException, Header, Request
from pydantic import BaseModel, Field, EmailStr
DB=os.getenv('AUTH_DB_PATH','/data/ava-auth.sqlite3'); SECRET=os.getenv('JWT_SECRET','change-me-in-production')
RATE_LIMIT_WINDOW=900
RATE_LIMIT_MAX=int(os.getenv('AUTH_RATE_LIMIT_MAX','8'))
FRONTEND_URL=os.getenv('FRONTEND_URL','https://ava-podcast-maker.onrender.com').rstrip('/')
def db():
 Path(DB).parent.mkdir(parents=True,exist_ok=True); c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
 c.execute('CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password_hash TEXT,created_at INTEGER)')
 try:c.execute('ALTER TABLE users ADD COLUMN full_name TEXT')
 except sqlite3.OperationalError:pass
 c.execute('CREATE TABLE IF NOT EXISTS password_resets(token_hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,expires_at INTEGER NOT NULL)')
 c.execute('CREATE TABLE IF NOT EXISTS email_verifications(token_hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,expires_at INTEGER NOT NULL)')
 c.execute('CREATE TABLE IF NOT EXISTS auth_rate_limits(bucket TEXT NOT NULL,identity TEXT NOT NULL,created_at INTEGER NOT NULL)')
 c.execute('CREATE INDEX IF NOT EXISTS idx_auth_rate_limits_lookup ON auth_rate_limits(bucket,identity,created_at)')
 try:c.execute('ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 1')
 except sqlite3.OperationalError:pass
 return c
def b64(x): return base64.urlsafe_b64encode(x).rstrip(b'=').decode()
def enforce_rate_limit(bucket,identity,limit=RATE_LIMIT_MAX):
 now=int(time.time()); identity=(identity or 'unknown')[:200]
 with db() as c:
  c.execute('DELETE FROM auth_rate_limits WHERE created_at<?',(now-RATE_LIMIT_WINDOW,))
  count=c.execute('SELECT COUNT(*) FROM auth_rate_limits WHERE bucket=? AND identity=? AND created_at>=?',(bucket,identity,now-RATE_LIMIT_WINDOW)).fetchone()[0]
  if count>=limit: raise HTTPException(429,'تعداد درخواست‌ها بیش از حد مجاز است. ۱۵ دقیقه دیگر دوباره تلاش کنید.')
  c.execute('INSERT INTO auth_rate_limits VALUES(?,?,?)',(bucket,identity,now))
def request_identity(request): return request.headers.get('x-forwarded-for') or (request.client.host if request.client else 'unknown')
def make_token(u):
 h=b64(b'{"alg":"HS256","typ":"JWT"}'); p=b64(json.dumps({'sub':u['id'],'email':u['email'],'exp':int(time.time())+86400}).encode()); s=b64(hmac.new(SECRET.encode(),(h+'.'+p).encode(),hashlib.sha256).digest()); return h+'.'+p+'.'+s
def hash_password(password):
 salt=os.urandom(16);return base64.b64encode(salt+hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=1)).decode()
def user_response(uid,email,name=''):
 return {'id':uid,'email':email,'full_name':name or ''}
class Credentials(BaseModel):
 email:EmailStr; password:str=Field(min_length=8,max_length=128); full_name:str=Field(default='',max_length=120)
class ResetRequest(BaseModel): email:EmailStr
class ResetPassword(BaseModel): token:str; password:str=Field(min_length=8,max_length=128)
app=FastAPI(title='Ava Auth Service',version='1.1')
@app.on_event('startup')
def validate_production_secret():
 if (os.getenv('ENVIRONMENT','').lower()=='production' or os.getenv('RENDER')) and (not os.getenv('JWT_SECRET') or len(SECRET)<32 or SECRET=='change-me-in-production'):
  raise RuntimeError('JWT_SECRET must be a strong, unique secret (32+ characters) in production')
@app.get('/health')
def health():return {'service':'auth-service','status':'ok'}
@app.post('/guest',status_code=201)
def guest_session(request:Request):
 # Guest identities are short-lived and rate-limited; they enable prompt-first
 # podcast creation without exposing any existing account or its data.
 enforce_rate_limit('guest-session-ip',request_identity(request),10)
 uid='guest_'+str(uuid.uuid4())
 header=b64(b'{"alg":"HS256","typ":"JWT"}')
 payload=b64(json.dumps({'sub':uid,'guest':True,'exp':int(time.time())+21600},separators=(',',':')).encode())
 signature=b64(hmac.new(SECRET.encode(),(header+'.'+payload).encode(),hashlib.sha256).digest())
 token=header+'.'+payload+'.'+signature
 return {'access_token':token,'token_type':'bearer','expires_in':21600,'user':{'id':uid,'guest':True}}

def send_email(to_email,subject,body):
 resend_key=os.getenv('RESEND_API_KEY');sender=os.getenv('EMAIL_FROM') or os.getenv('SMTP_FROM')
 if resend_key and sender:
  try:
   payload=json.dumps({'from':sender,'to':[to_email],'subject':subject,'text':body}).encode()
   request=urllib.request.Request('https://api.resend.com/emails',data=payload,headers={'Authorization':'Bearer '+resend_key,'Content-Type':'application/json'},method='POST')
   with urllib.request.urlopen(request,timeout=20) as response:
    return 200<=response.status<300
  except urllib.error.HTTPError as error:
   try:
    provider_payload=json.loads(error.read().decode('utf-8'))
    provider_error=str(provider_payload.get('message') or provider_payload.get('name') or provider_payload.get('error') or 'unknown_provider_error')[:300]
   except Exception: provider_error='unknown_provider_error'
   logger.error('Resend delivery rejected: http_status=%s provider_message=%s',error.code,provider_error)
   return False
  except Exception as error:
   logger.error('Resend delivery failed: exception_type=%s',type(error).__name__)
   return False
 host=os.getenv('SMTP_HOST');sender=os.getenv('SMTP_FROM');user=os.getenv('SMTP_USER');password=os.getenv('SMTP_PASSWORD')
 if not all((host,sender,user,password)):return False
 msg=EmailMessage();msg['Subject']=subject;msg['From']=sender;msg['To']=to_email;msg.set_content(body)
 try:
  with smtplib.SMTP(host,int(os.getenv('SMTP_PORT','587')),timeout=15) as server:
   server.starttls();server.login(user,password);server.send_message(msg)
  return True
 except Exception as error:
  logger.error('SMTP delivery failed: exception_type=%s',type(error).__name__)
  return False
@app.get('/readiness')
def readiness():
 resend=bool(os.getenv('RESEND_API_KEY') and os.getenv('EMAIL_FROM'))
 smtp=bool(os.getenv('SMTP_HOST') and os.getenv('SMTP_FROM') and os.getenv('SMTP_USER') and os.getenv('SMTP_PASSWORD'))
 return {'service':'auth-service','status':'ok','registration_email_ready':resend or smtp,'email_provider':'resend' if resend else 'smtp' if smtp else None,'required_if_using_resend':['RESEND_API_KEY','EMAIL_FROM'],'required_if_using_smtp':['SMTP_HOST','SMTP_FROM','SMTP_USER','SMTP_PASSWORD'],'frontend_url':FRONTEND_URL}
def create_verification(uid,email):
 raw=secrets.token_urlsafe(32);digest=hashlib.sha256(raw.encode()).hexdigest()
 with db() as c:c.execute('INSERT INTO email_verifications VALUES(?,?,?)',(digest,uid,int(time.time())+86400))
 link=FRONTEND_URL+'/verify-email?token='+urllib.parse.quote(raw)
 sent=send_email(email,'تأیید ایمیل آوا','برای فعال‌سازی حساب آوا روی لینک زیر بزنید. لینک تا ۲۴ ساعت معتبر است:\n'+link+'\nاگر شما ثبت‌نام نکرده‌اید، این ایمیل را نادیده بگیرید.')
 if not sent:
  with db() as c:c.execute('DELETE FROM email_verifications WHERE token_hash=?',(digest,))
 return sent
@app.post('/register',status_code=201)
def register(b:Credentials,request:Request):
 enforce_rate_limit('register-ip',request_identity(request),30)
 enforce_rate_limit('register-email',b.email.lower(),3)
 uid=str(uuid.uuid4());email=b.email.lower()
 try:
  with db() as c:c.execute('INSERT INTO users(id,email,password_hash,created_at,full_name,email_verified) VALUES(?,?,?,?,?,?)',(uid,email,hash_password(b.password),int(time.time()),b.full_name.strip(),0))
 except sqlite3.IntegrityError:raise HTTPException(409,'این ایمیل قبلاً ثبت شده است')
 if not create_verification(uid,email):
  with db() as c:
   c.execute('DELETE FROM email_verifications WHERE user_id=?',(uid,))
   c.execute('DELETE FROM users WHERE id=?',(uid,))
  raise HTTPException(503,'ثبت‌نام انجام نشد چون سرویس ایمیل تأیید پیام را نپذیرفت. آدرس فرستنده/دامنه و محدودیت گیرنده در Resend یا تنظیمات SMTP را بررسی کنید؛ سپس دوباره تلاش کنید.')
 return {'message':'حساب ساخته شد. لینک تأیید به ایمیل شما ارسال شده است.'}
@app.post('/verify-email')
def verify_email(payload:dict):
 token=payload.get('token','')
 if not token:raise HTTPException(400,'لینک تأیید نامعتبر است')
 digest=hashlib.sha256(token.encode()).hexdigest()
 with db() as c:
  r=c.execute('SELECT user_id,expires_at FROM email_verifications WHERE token_hash=?',(digest,)).fetchone()
  if not r or r['expires_at']<int(time.time()):raise HTTPException(400,'لینک تأیید نامعتبر یا منقضی شده است')
  c.execute('UPDATE users SET email_verified=1 WHERE id=?',(r['user_id'],));c.execute('DELETE FROM email_verifications WHERE user_id=?',(r['user_id'],))
 return {'message':'ایمیل با موفقیت تأیید شد. حالا وارد حساب شوید.'}
@app.post('/resend-verification')
def resend_verification(b:ResetRequest,request:Request):
 enforce_rate_limit('resend-verification-ip',request_identity(request),4)
 enforce_rate_limit('resend-verification-email',b.email.lower(),3)
 with db() as c:r=c.execute('SELECT id,email,email_verified FROM users WHERE email=?',(b.email.lower(),)).fetchone()
 if r and not r['email_verified']:
  with db() as c:c.execute('DELETE FROM email_verifications WHERE user_id=?',(r['id'],))
  if not create_verification(r['id'],r['email']):raise HTTPException(503,'ارسال ایمیل تأیید ناموفق بود')
 return {'message':'اگر حساب تأییدنشده‌ای با این ایمیل وجود داشته باشد، لینک تأیید ارسال می‌شود.'}
@app.post('/login')
def login(b:Credentials,request:Request):
 enforce_rate_limit('login-ip',request_identity(request),12)
 enforce_rate_limit('login-email',b.email.lower(),8)
 with db() as c:r=c.execute('SELECT * FROM users WHERE email=?',(b.email.lower(),)).fetchone()
 if not r or not r['password_hash']:raise HTTPException(401,'ایمیل یا رمز عبور اشتباه است')
 if not r['email_verified']:raise HTTPException(403,'ابتدا ایمیل خود را از طریق لینک ارسال‌شده تأیید کنید')
 stored=base64.b64decode(r['password_hash']);check=hashlib.scrypt(b.password.encode(),salt=stored[:16],n=16384,r=8,p=1)
 if not hmac.compare_digest(stored[16:],check):raise HTTPException(401,'ایمیل یا رمز عبور اشتباه است')
 u=user_response(r['id'],r['email'],r['full_name']);return {'access_token':make_token(u),'token_type':'bearer','user':u}
def send_reset(to_email,raw_token):
 link=FRONTEND_URL+'/reset-password?token='+urllib.parse.quote(raw_token)
 sent=send_email(to_email,'بازیابی رمز عبور آوا','برای تنظیم رمز عبور جدید روی لینک زیر بزنید. لینک تا ۳۰ دقیقه معتبر است:\n'+link+'\nاگر شما درخواست بازیابی نکرده‌اید، این ایمیل را نادیده بگیرید.')
 return sent
@app.post('/forgot-password')
def forgot(b:ResetRequest,request:Request):
 enforce_rate_limit('forgot-password-ip',request_identity(request),8)
 enforce_rate_limit('forgot-password-email',b.email.lower(),3)
 with db() as c:r=c.execute('SELECT id FROM users WHERE email=?',(b.email.lower(),)).fetchone()
 if r:
  raw=secrets.token_urlsafe(32);digest=hashlib.sha256(raw.encode()).hexdigest()
  with db() as c:c.execute('INSERT INTO password_resets VALUES(?,?,?)',(digest,r['id'],int(time.time())+1800))
  if not send_reset(b.email.lower(),raw):
   with db() as c:c.execute('DELETE FROM password_resets WHERE token_hash=?',(digest,))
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
  if not authorization.startswith('Bearer '): raise ValueError()
  h,p,s=authorization[7:].split('.')
  header=json.loads(base64.urlsafe_b64decode(h+'='*((4-len(h)%4)%4)))
  data=json.loads(base64.urlsafe_b64decode(p+'='*((4-len(p)%4)%4)))
  expected=b64(hmac.new(SECRET.encode(),(h+'.'+p).encode(),hashlib.sha256).digest())
  if header.get('alg')!='HS256' or header.get('typ')!='JWT' or not hmac.compare_digest(s,expected) or int(data['exp'])<time.time() or not data.get('sub'):raise ValueError()
 except Exception:raise HTTPException(401,'توکن نامعتبر یا منقضی شده است')
 # Guest sessions are not stored in the users table; return identity from the JWT.
 if data.get('guest') is True:
  return {'id': data['sub'], 'email': '', 'full_name': '', 'guest': True}
 with db() as c:r=c.execute('SELECT id,email,full_name FROM users WHERE id=?',(data['sub'],)).fetchone()
 if not r:raise HTTPException(401,'کاربر پیدا نشد')
 return user_response(r['id'],r['email'],r['full_name'])
@app.get('/contract')
def contract():return {'service':'auth','implemented':['POST /register','POST /login','POST /forgot-password','POST /reset-password','GET /me','POST /guest'],'status':'implemented'}
