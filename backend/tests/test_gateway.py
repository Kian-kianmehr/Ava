import importlib.util
from pathlib import Path
from fastapi.testclient import TestClient

def load_app(name, path):
 spec=importlib.util.spec_from_file_location(name,Path(__file__).resolve().parents[1]/path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
gateway=load_app('ava_gateway','services/api-gateway/app/main.py')
class FakeResponse:
 status_code=200;content=b'{\"voices\":[]}';text=content.decode()
 headers={'content-type':'application/json'}
def test_gateway_routes_to_service(monkeypatch):
 class FakeClient:
  async def request(self,*args,**kwargs):assert args[1]=='http://voices-service:8003/catalog';return FakeResponse()
 monkeypatch.setattr(gateway,'client',FakeClient());r=TestClient(gateway.app).get('/voices/catalog');assert r.status_code==200 and r.json()=={'voices':[]}
def test_gateway_unknown_route():assert TestClient(gateway.app).get('/unknown/thing').status_code==404


def test_gateway_health_is_liveness_not_upstream_probe():
    response = TestClient(gateway.app).get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "api-gateway"
    assert body["status"] == "ok"
    assert "services" not in body


def test_gateway_cors_allows_frontend_request_id_header():
    response = TestClient(gateway.app).options(
        "/auth/login",
        headers={
            "Origin": "https://ava-podcast-maker.onrender.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,x-request-id",
        },
    )
    assert response.status_code == 200
    assert "x-request-id" in response.headers.get("access-control-allow-headers", "").lower()
