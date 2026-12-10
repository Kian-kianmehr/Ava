import importlib.util
from pathlib import Path
from fastapi.testclient import TestClient

def load_app(name, path):
 spec=importlib.util.spec_from_file_location(name,Path(__file__).resolve().parents[1]/path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
gateway=load_app('ava_gateway','services/api-gateway/app/main.py')
class FakeResponse:
 status_code=200;content=b'{\"voices\":[]}'
 headers={'content-type':'application/json'}
def test_gateway_routes_to_service(monkeypatch):
 class FakeClient:
  async def request(self,*args,**kwargs):assert args[1]=='http://voices-service:8003/catalog';return FakeResponse()
 monkeypatch.setattr(gateway,'client',FakeClient());r=TestClient(gateway.app).get('/voices/catalog');assert r.status_code==200 and r.json()=={'voices':[]}
def test_gateway_unknown_route():assert TestClient(gateway.app).get('/unknown/thing').status_code==404
