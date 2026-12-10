import os
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI,HTTPException,Request
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
def service_url(name,default):
 v=os.getenv(name,default).rstrip('/');return v if '://' in v else 'http://'+v
SERVICES={'auth':service_url('AUTH_SERVICE_URL','http://auth-service:8001'),'podcasts':service_url('PODCAST_SERVICE_URL','http://podcast-service:8002'),'voices':service_url('VOICE_SERVICE_URL','http://voices-service:8003'),'sources':service_url('SOURCE_SERVICE_URL','http://sources-service:8004'),'generation':service_url('GENERATION_SERVICE_URL','http://generation-service:8005')}
client=None
@asynccontextmanager
async def lifespan(app):
 global client;client=httpx.AsyncClient(timeout=httpx.Timeout(600,connect=5));yield;await client.aclose()
app=FastAPI(title='Ava API Gateway',version='1.0',lifespan=lifespan)
origins=[x.strip() for x in os.getenv('CORS_ORIGINS','https://ava-podcast-maker.onrender.com,http://localhost:5173').split(',') if x.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=True,allow_methods=['GET','POST','PUT','PATCH','DELETE','OPTIONS'],allow_headers=['Authorization','Content-Type','Accept'])
@app.get('/health')
async def health():return {'service':'api-gateway','status':'ok','routes':list(SERVICES)}
@app.api_route('/{service}',methods=['GET','POST','PUT','PATCH','DELETE','OPTIONS'])
@app.api_route('/{service}/{path:path}',methods=['GET','POST','PUT','PATCH','DELETE','OPTIONS'])
async def proxy(service:str,request:Request,path:str=''):
 base=SERVICES.get(service)
 if not base:raise HTTPException(404,'Unknown service route')
 try:upstream=await client.request(request.method,(base+'/'+path).rstrip('/'),params=request.query_params,content=await request.body(),headers={k:v for k,v in request.headers.items() if k.lower() not in {'host','content-length','origin'}})
 except httpx.RequestError as exc:raise HTTPException(502,detail='Upstream service unavailable: '+service) from exc
 headers={k:v for k,v in upstream.headers.items() if k.lower() not in {'content-encoding','transfer-encoding','connection','content-length'}}
 return Response(content=upstream.content,status_code=upstream.status_code,headers=headers)
