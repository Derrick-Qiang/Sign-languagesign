import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from slbridge import communication_routes as routes


class UpstreamResponse:
    status_code = 200
    headers = {'content-type': 'application/json'}
    content = b'{"configured": true, "restart_required": false}'


def test_llm_config_is_proxied_to_the_recognition_service(monkeypatch):
    calls = []

    class Client:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def request(self, method, path, **kwargs):
            calls.append((self.kwargs.get('base_url'), method, path, kwargs))
            return UpstreamResponse()

    monkeypatch.setattr(routes.httpx, 'AsyncClient', Client)
    app = FastAPI()
    gateway = SimpleNamespace(base_url='http://127.0.0.1:8765', token='private-token')
    routes.mount_communication_routes(app, gateway)
    with TestClient(app) as client:
        assert client.get('/v1/config/llm').json() == {'configured': True, 'restart_required': False}
        assert client.put('/v1/config/llm', json={'thinking': 'disabled'}).status_code == 200
    assert calls[0][0] == 'http://127.0.0.1:8765'
    assert calls[0][1] == 'GET' and calls[0][2] == '/v1/config/llm'
    assert calls[0][3]['headers']['Authorization'] == 'Bearer private-token'
    assert calls[1][1] == 'PUT'
    assert json.loads(calls[1][3]['content']) == {'thinking': 'disabled'}
    assert 'private-token' not in json.dumps(calls[0][0])


def test_llm_config_reports_unconfigured_without_a_recognition_service():
    app = FastAPI()
    routes.mount_communication_routes(app, None)
    with TestClient(app) as client:
        data = client.get('/v1/config/llm').json()
        assert data['configured'] is False
        assert data['reason'] == 'recognition_not_configured'
        assert client.put('/v1/config/llm', json={}).status_code == 503