import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from slbridge import realtime_service as m
from slbridge.config_routes import mount_config_routes


def make(tmp_path, **llm):
    slrt = tmp_path/'slrt.json'
    slrt.write_text(json.dumps({'device': 'cpu', 'pose_backend': 'rtmpose-experimental'}))
    path = tmp_path/'realtime.json'
    path.write_text(json.dumps(
        {'schema_version': 1, 'slrt_config_file': 'slrt.json', 'llm': llm}, indent=2))
    return path, m.RealtimeConfig.from_file(path)


def client(path, initial):
    app = FastAPI()
    mount_config_routes(app, path=path, initial=initial)
    return TestClient(app)


def test_get_reports_configured_state_without_returning_the_plaintext_key(tmp_path):
    secret = 'sk-very-private-value-1234567890'
    credentials = tmp_path/'credentials.yaml'
    credentials.write_text('refs:\n  WB_PROXY_API_KEY: ' + secret + '\n')
    path, initial = make(tmp_path, enabled=False, credentials_file=str(credentials))
    with client(path, initial) as api:
        data = api.get('/v1/config/llm').json()
    assert data['configured'] is True
    assert data['restart_required'] is False
    assert data['llm']['credentials_configured'] is True
    assert 'api_key' not in data['llm']
    assert secret not in json.dumps(data)


def test_put_saves_a_public_deepseek_origin_and_keeps_the_key_out_of_realtime_json(tmp_path):
    secret = 'sk-test-secret-123456'
    credentials = tmp_path/'credentials.yaml'
    path, initial = make(tmp_path, enabled=False, credentials_file=str(credentials))
    body = {'enabled': True, 'base_url': 'https://api.deepseek.com', 'model': 'deepseek-flash',
            'thinking': 'disabled', 'api_key_env': 'DEEPSEEK_API_KEY',
            'credentials_ref': 'DEEPSEEK_API_KEY', 'timeout_seconds': 8, 'max_tokens': 1024,
            'api_key': secret}
    with client(path, initial) as api:
        response = api.put('/v1/config/llm', json=body)
        assert response.status_code == 200
        data = response.json()
        assert data['saved'] is True and data['restart_required'] is True
        assert data['llm']['base_url'] == 'https://api.deepseek.com'
        assert data['llm']['thinking'] == 'disabled'
        assert data['llm']['credentials_configured'] is True
        assert secret not in json.dumps(data)
        saved = json.loads(path.read_text())
        assert saved['llm']['base_url'] == 'https://api.deepseek.com'
        assert saved['llm']['thinking'] == 'disabled'
        assert saved['llm']['enabled'] is True
        assert 'api_key' not in saved['llm']
        assert secret not in path.read_text()
        assert secret in credentials.read_text()
        assert m.RealtimeConfig.from_file(path).llm['enabled'] is True
        assert api.get('/v1/config/llm').json()['restart_required'] is True


def test_put_rejects_unknown_fields_unsupported_schemes_and_private_addresses(tmp_path):
    path, initial = make(tmp_path)
    with client(path, initial) as api:
        assert api.put('/v1/config/llm', json={'endpoint': 'http://example.com'}).status_code == 422
        assert api.put('/v1/config/llm', json={'credentials_file': '/tmp/other.yaml'}).status_code == 422
        assert api.put('/v1/config/llm', json={'base_url': 'ftp://api.deepseek.com'}).status_code == 422
        assert api.put('/v1/config/llm', json={'base_url': 'http://10.0.0.1:8788/v1'}).status_code == 422
        assert api.put('/v1/config/llm', json={'timeout_seconds': 0}).status_code == 422
        assert api.put('/v1/config/llm', json={'thinking': 'auto'}).status_code == 422


def test_put_validation_failure_leaves_the_file_byte_identical(tmp_path):
    path, initial = make(tmp_path)
    before = path.read_bytes()
    with client(path, initial) as api:
        assert api.put('/v1/config/llm', json={'max_tokens': 4}).status_code == 422
    assert path.read_bytes() == before
    assert not (tmp_path/'realtime.json.tmp').exists()


def test_config_endpoints_report_unavailable_without_a_realtime_file():
    app = FastAPI()
    mount_config_routes(app, path=None, initial=None)
    with TestClient(app) as api:
        data = api.get('/v1/config/llm').json()
        assert data['configured'] is False
        assert api.put('/v1/config/llm', json={'enabled': True}).status_code == 409

def test_get_returns_the_deepseek_default_when_the_file_only_has_enabled_false(tmp_path):
    path, initial = make(tmp_path, enabled=False)
    with client(path, initial) as api:
        llm = api.get('/v1/config/llm').json()['llm']
    assert llm['base_url'] == 'https://api.deepseek.com'
    assert llm['model'] == 'deepseek-flash'
    assert llm['thinking'] == 'default'

class _FakeRealtime:
    def __init__(self):
        self.config = SimpleNamespace(source_sha256='old')
        self.calls = []

    def reload_llm(self, llm, *, source_sha256=None):
        self.calls.append((dict(llm), source_sha256))
        self.config.source_sha256 = source_sha256


def test_put_applies_configuration_without_restart_when_idle(tmp_path):
    path, initial = make(tmp_path, enabled=False)
    app = FastAPI()
    fake = _FakeRealtime()
    app.state.realtime = fake
    mount_config_routes(app, path=path, initial=initial)
    with TestClient(app) as api:
        data = api.put('/v1/config/llm', json={'thinking': 'disabled'}).json()
        assert data['applied'] is True
        assert data['restart_required'] is False
        assert fake.calls[0][0]['thinking'] == 'disabled'
        assert api.get('/v1/config/llm').json()['restart_required'] is False


def test_put_reports_busy_session_and_keeps_restart_required(tmp_path):
    from slbridge.runtime import RuntimeBusy

    class BusyRealtime(_FakeRealtime):
        def reload_llm(self, llm, *, source_sha256=None):
            raise RuntimeBusy('busy')

    path, initial = make(tmp_path, enabled=False)
    app = FastAPI()
    app.state.realtime = BusyRealtime()
    mount_config_routes(app, path=path, initial=initial)
    with TestClient(app) as api:
        data = api.put('/v1/config/llm', json={'thinking': 'disabled'}).json()
        assert data['saved'] is True
        assert data['applied'] is False
        assert data['restart_required'] is True
        assert data['apply_error'] == 'RuntimeBusy'