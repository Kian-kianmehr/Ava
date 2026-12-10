from fastapi.testclient import TestClient
from backend.services.api_gateway.app import main as gateway
class FakeResponse:
 status_code=200;content=b'{"voices":[]}'
 headers={'content-type':'application/json'}
def test_gateway_routes_to_service(monkeypatch):
 class FakeClient:
  async def request(self,*args,**kwargs):assert args[1]=='http://voices-service:8003/catalog';return FakeResponse()
 monkeypatch.setattr(gateway,'client',FakeClient());r=TestClient(gateway.app).get('/voices/catalog');assert r.status_code==200 and r.json()=={'voices':[]}
def test_gateway_unknown_route():assert TestClient(gateway.app).get('/unknown/thing').status_code==404
