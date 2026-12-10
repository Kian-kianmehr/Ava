import asyncio,json,os,sqlite3,time,uuid
from pathlib import Path
import httpx
from fastapi import FastAPI,HTTPException,BackgroundTasks
from fastapi.responses import FileResponse\nfrom fastapi import Header
from pydantic import BaseModel,Field
DB=os.getenv('GENERATION_DB_PATH','/data/ava-jobs.sqlite3'); AUDIO_DIR=Path(os.getenv('AUDIO_STORAGE_DIR','/data/audio'));AUDIO_DIR.mkdir(parents=True,exist_ok=True)
def db():
 Path(DB).parent.mkdir(parents=True,exist_ok=True);c=sqlite3.connect(DB);c.row_factory=sqlite3.Row;c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,status TEXT,progress INTEGER,message TEXT,request TEXT,podcast_id TEXT,script TEXT,audio_file TEXT,error TEXT,created_at INTEGER,updated_at INTEGER)');return c
class JobRequest(BaseModel):topic:str=Field(min_length=2,max_length=1000);duration_minutes:int=Field(ge=20,le=60);format:str='گفت‌وگو';tone:str='هوشمند و خودمانی';audience:str='علاقه‌مندان کنجکاو';speakers:int=Field(default=2,ge=1,le=3);voice_id:str='fa-default';sources:list[str]=[];podcast_id:str|None=None
async def script_provider(req):
 key=os.getenv('OPENAI_API_KEY')
 if not key:raise RuntimeError('OPENAI_API_KEY برای تولید متن واقعی تنظیم نشده است')
 words=req['duration_minutes']*115;prompt='Write a long, coherent Persian spoken podcast script around '+str(words)+' words. Topic: '+req['topic']+'. Format: '+req['format']+'. Tone: '+req['tone']+'. Audience: '+req['audience']+'. Speakers: '+str(req['speakers'])+'. Source notes: '+str(req.get('sources',[]))+'. Include an engaging opening, detailed educational body, natural transitions and conclusion. Return only spoken script in Persian.'
 async with httpx.AsyncClient(timeout=240) as c:
  r=await c.post('https://api.openai.com/v1/chat/completions',headers={'Authorization':'Bearer '+key},json={'model':os.getenv('OPENAI_MODEL','gpt-4o-mini'),'messages':[{'role':'user','content':prompt}],'temperature':0.65});r.raise_for_status();return r.json()['choices'][0]['message']['content']
async def audio_provider(script,voice_id):
 key=os.getenv('ELEVENLABS_API_KEY');voice=os.getenv('ELEVENLABS_MALE_VOICE_ID') if voice_id=='fa-male' else os.getenv('ELEVENLABS_VOICE_ID')
 if not key or not voice:raise RuntimeError('ELEVENLABS_API_KEY و ELEVENLABS_VOICE_ID برای تولید صوت لازم هستند')
 chunks=[];current=''
 for paragraph in script.split('\n'):
  if len(current)+len(paragraph)>3800 and current:chunks.append(current);current=paragraph
  else:current=(current+'\n'+paragraph).strip()
 if current:chunks.append(current)
 output=[]
 async with httpx.AsyncClient(timeout=600) as c:
  for chunk in chunks:
   r=await c.post('https://api.elevenlabs.io/v1/text-to-speech/'+voice,headers={'xi-api-key':key,'Accept':'audio/mpeg','Content-Type':'application/json'},json={'text':chunk,'model_id':os.getenv('ELEVENLABS_MODEL','eleven_multilingual_v2'),'voice_settings':{'stability':0.45,'similarity_boost':0.75}});r.raise_for_status();output.append(r.content)
 return b''.join(output)
