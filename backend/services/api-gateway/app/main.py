import json,os,logging,uuid
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI,HTTPException,Request
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
def service_url(name,default):
 v=os.getenv(name,default).rstrip('/');return v if '://' in v else 'http://'+v
SERVICES={'auth':service_url('AUTH_SERVICE_URL','http://auth-service:8001'),'podcasts':service_url('PODCAST_SERVICE_URL','http://podcast-service:8002'),'voices':service_url('VOICE_SERVICE_URL','http://voices-service:8003'),'sources':service_url('SOURCE_SERVICE_URL','http://sources-service:8004'),'generation':service_url('GENERATION_SERVICE_URL','http://generation-service:8005')}
client=None
logger=logging.getLogger('ava.gateway')
@asynccontextmanager
async def lifespan(app):
 global client;client=httpx.AsyncClient(timeout=httpx.Timeout(600,connect=5));yield;await client.aclose()
app=FastAPI(title='Ava API Gateway',version='1.0',lifespan=lifespan)
origins=[x.strip() for x in os.getenv('CORS_ORIGINS','https://ava-podcast-maker.onrender.com,http://localhost:5173').split(',') if x.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=True,allow_methods=['GET','POST','PUT','PATCH','DELETE','OPTIONS'],allow_headers=['Authorization','Content-Type','Accept','X-Request-ID'])
@app.get('/health')
async def health():
 # Liveness only. Upstream probes belong on /ready — a 503 here makes Render
 # restart the gateway whenever a free-tier dependency is cold, which looks
 # like a total API outage to the frontend.
 return {'service':'api-gateway','status':'ok'}
@app.get('/ready')
async def ready():
 checks={}
 for name,url in SERVICES.items():
  try:
   response=await client.get(url+'/health',timeout=5)
   checks[name]={'status':'ok' if response.status_code==200 else 'unhealthy','http_status':response.status_code}
  except httpx.RequestError:
   checks[name]={'status':'unreachable'}
 healthy=all(x['status']=='ok' for x in checks.values())
 return Response(content=json.dumps({'service':'api-gateway','status':'ok' if healthy else 'degraded','services':checks},ensure_ascii=False),status_code=200 if healthy else 503,media_type='application/json')
@app.api_route('/{service}',methods=['GET','POST','PUT','PATCH','DELETE','OPTIONS'])
@app.api_route('/{service}/{path:path}',methods=['GET','POST','PUT','PATCH','DELETE','OPTIONS'])
async def proxy(service:str,request:Request,path:str=''):
 request_id=request.headers.get('x-request-id') or str(uuid.uuid4())
 base=SERVICES.get(service)
 if not base:raise HTTPException(404,'Unknown service route')
 try:
  # Drop hop-by-hop and client encoding preferences so upstream returns plain JSON
  # (Render/Cloudflare often respond with br; forwarding Accept-Encoding caused
  # compressed bodies to be treated as raw JSON and then re-sent without Content-Encoding).
  headers={k:v for k,v in request.headers.items() if k.lower() not in {'host','content-length','origin','x-forwarded-for','accept-encoding'}}
  headers['x-request-id']=request_id
  headers['accept-encoding']='identity'
  if request.client: headers['x-forwarded-for']=request.client.host
  upstream=await client.request(request.method,(base+'/'+path).rstrip('/'),params=request.query_params,content=await request.body(),headers=headers)
 except httpx.RequestError as exc:
  logger.error(json.dumps({'request_id':request_id,'service':service,'path':'/'+path,'method':request.method,'category':'upstream_network_error'},ensure_ascii=False))
  raise HTTPException(502,detail='Upstream service unavailable: '+service) from exc
 content_type=upstream.headers.get('content-type','') or ''
 auth_payload=None
 auth_diag={}
 preview=''
 if service=='auth':
  try:
   auth_payload=upstream.json()
   auth_diag={'json_valid':True,'json_type':type(auth_payload).__name__,'json_keys':sorted(auth_payload.keys()) if isinstance(auth_payload,dict) else [],'has_access_token':bool(auth_payload.get('access_token')) if isinstance(auth_payload,dict) else False,'access_token_length':len(auth_payload.get('access_token','')) if isinstance(auth_payload,dict) and isinstance(auth_payload.get('access_token'),str) else 0,'has_user_object':isinstance(auth_payload.get('user'),dict) if isinstance(auth_payload,dict) else False}
   preview='[auth body omitted]'
  except Exception as parse_exc:
   raw_preview=''
   try:
    raw_preview=(upstream.text or '')[:200].replace('\n',' ')
   except Exception:
    raw_preview=f'bytes={len(upstream.content)}'
   auth_diag={'json_valid':False,'json_type':'invalid','json_keys':[],'has_access_token':False,'access_token_length':0,'has_user_object':False,'parse_error':type(parse_exc).__name__,'raw_preview':raw_preview}
   preview=raw_preview
 else:
  try:
   preview=upstream.text[:160].replace('\n',' ')
  except Exception:
   preview=f'bytes={len(upstream.content)}'
 logger.info(json.dumps({'request_id':request_id,'service':service,'path':'/'+path,'method':request.method,'status':upstream.status_code,'content_type':content_type,'body_bytes':len(upstream.content),'auth_response_diagnostics':auth_diag,'body_preview':preview},ensure_ascii=False))
 out_headers={k:v for k,v in upstream.headers.items() if k.lower() not in {'content-encoding','transfer-encoding','connection','content-length'}}
 out_headers['x-request-id']=request_id
 if service=='auth' and auth_diag.get('json_valid') and auth_payload is not None:
  out_headers['content-type']='application/json; charset=utf-8'
  return Response(content=json.dumps(auth_payload,ensure_ascii=False,separators=(',',':')).encode('utf-8'),status_code=upstream.status_code,headers=out_headers)
 if service=='auth' and 200 <= upstream.status_code < 300 and not auth_diag.get('json_valid'):
  logger.error(json.dumps({'request_id':request_id,'service':'auth','path':'/'+path,'category':'invalid_upstream_json','status':upstream.status_code,'body_bytes':len(upstream.content),'auth_response_diagnostics':auth_diag},ensure_ascii=False))
  # Prefer decoded text when available so we never forward raw br/gzip bytes without encoding header.
  try:
   body=upstream.text.encode('utf-8')
   out_headers['content-type']='application/json; charset=utf-8'
  except Exception:
   body=upstream.content
   out_headers['content-type']=content_type or 'application/octet-stream'
  return Response(content=body,status_code=upstream.status_code,headers=out_headers)
 return Response(content=upstream.content,status_code=upstream.status_code,headers=out_headers)
