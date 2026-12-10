import os
from fastapi import FastAPI,HTTPException
app=FastAPI(title='Ava Voices Service',version='1.0')
CATALOG=[{'id':'fa-default','name':'آوا','gender':'زن','description':'روایت فارسی گرم و شفاف','provider':'elevenlabs','provider_voice_id':os.getenv('ELEVENLABS_VOICE_ID','')},{'id':'fa-male','name':'آرمان','gender':'مرد','description':'صدای آرام و عمیق فارسی','provider':'elevenlabs','provider_voice_id':os.getenv('ELEVENLABS_MALE_VOICE_ID','')}]
def public(v):return {k:x for k,x in v.items() if k!='provider_voice_id'}
@app.get('/health')
def health():return {'service':'voices-service','status':'ok'}
@app.get('/catalog')
def catalog():return {'voices':[public(v) for v in CATALOG]}
@app.get('/catalog/{voice_id}')
def voice(voice_id:str):
 v=next((x for x in CATALOG if x['id']==voice_id),None)
 if not v:raise HTTPException(404,'صدا پیدا نشد')
 return public(v)
@app.get('/providers')
def providers():return {'providers':[{'id':'elevenlabs','configured':bool(os.getenv('ELEVENLABS_API_KEY'))}]}
@app.get('/contract')
def contract():return {'service':'voices','implemented':['GET /catalog','GET /catalog/{voice_id}','GET /providers'],'status':'provider-agnostic'}
