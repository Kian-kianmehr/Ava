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
  headers={k:v for k,v in request.headers.items() if k.lower() not in {'host','content-length','origin','x-forwarded-for'}}
  headers['x-request-id']=request_id
  if request.client: headers['x-forwarded-for']=request.client.host
  upstream=await client.request(request.method,(base+'/'+path).rstrip('/'),params=request.query_params,content=await request.body(),headers=headers)
 except httpx.RequestError as exc:
  logger.error(json.dumps({'request_id':request_id,'service':service,'path':'/'+path,'method':request.method,'category':'upstream_network_error'},ensure_ascii=False))
  raise HTTPException(502,detail='Upstream service unavailable: '+service) from exc
 content_type=upstream.headers.get('content-type','')
 if service=='auth':
  try:
   auth_payload=json.loads(upstream.content)
   auth_diag={'json_valid':True,'json_type':type(auth_payload).__name__,'json_keys':sorted(auth_payload.keys()) if isinstance(auth_payload,dict) else [],'has_access_token':bool(auth_payload.get('access_token')) if isinstance(auth_payload,dict) else False,'access_token_length':len(auth_payload.get('access_token','')) if isinstance(auth_payload,dict) and isinstance(auth_payload.get('access_token'),str) else 0,'has_user_object':isinstance(auth_payload.get('user'),dict) if isinstance(auth_payload,dict) else False}
  except (ValueError,TypeError):
   auth_diag={'json_valid':False,'json_type':'invalid','json_keys':[],'has_access_token':False,'access_token_length':0,'has_user_object':False}
  preview='[auth body omitted]'
 else:
  auth_diag={}
  preview=upstream.text[:160].replace('\\n',' ')
 logger.info(json.dumps({'request_id':request_id,'service':service,'path':'/'+path,'method':request.method,'status':upstream.status_code,'content_type':content_type,'body_bytes':len(upstream.content),'auth_response_diagnostics':auth_diag,'body_preview':preview},ensure_ascii=False))
 headers={k:v for k,v in upstream.headers.items() if k.lower() not in {'content-encoding','transfer-encoding','connection','content-length'}}
 headers['x-request-id']=request_id
 # Re-encode auth JSON at the gateway boundary instead of forwarding upstream
 # bytes/headers verbatim. This prevents a successful 201 auth response from
 # reaching browsers with mismatched encoding or transport metadata.
 if service=='auth' and auth_diag.get('json_valid'):
  headers['content-type']='application/json; charset=utf-8'
  return Response(content=json.dumps(auth_payload,ensure_ascii=False,separators=(',',':')).encode('utf-8'),status_code=upstream.status_code,headers=headers)
 if service=='auth' and 200 <= upstream.status_code < 300 and not auth_diag.get('json_valid'):
  logger.error(json.dumps({'request_id':request_id,'service':'auth','path':'/'+path,'category':'invalid_upstream_json','status':upstream.status_code,'body_bytes':len(upstream.content)},ensure_ascii=False))
  return Response(content=json.dumps({'detail':'Auth service returned invalid JSON','request_id':request_id},ensure_ascii=False),status_code=502,media_type='application/json')
 return Response(content=upstream.content,status_code=upstream.status_code,headers=headers)
