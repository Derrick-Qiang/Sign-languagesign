from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from slbridge.learning_demo import main
from slbridge.product.communication_routes import mount_communication_routes


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / 'prototypes/archive'
LEGACY = ROOT / 'docs/product-prototype'
PAGE = 'SignBridge_Journey_2.5D.html'
WASM = 'vendor/mediapipe/wasm/vision_wasm_internal.wasm'


def test_legacy_demo_cli_mounts_archived_page_with_shared_mediapipe(monkeypatch):
    def check_app(app, **options):
        with TestClient(app) as client:
            page = client.get('/learning-demo/')
            assert page.status_code == 200
            assert page.content == (ARCHIVE / PAGE).read_bytes()
            asset = client.get('/learning-demo/' + WASM)
            if (LEGACY / WASM).is_file():
                assert asset.status_code == 200
                assert asset.headers['content-type'] == 'application/wasm'
                assert asset.content == (LEGACY / WASM).read_bytes()
            else:
                assert asset.status_code == 404
            assert client.get('/learning-demo/imports/frond.zip').status_code == 404
        assert options['host'] == '127.0.0.1'
        assert options['port'] == 8794

    monkeypatch.setattr(uvicorn, 'run', check_app)
    assert main([]) == 0


def test_legacy_product_configuration_can_mount_the_archived_page(monkeypatch):
    assert (LEGACY / PAGE).samefile(ARCHIVE / PAGE)
    assert (ARCHIVE / 'vendor/mediapipe').resolve() == (LEGACY / 'vendor/mediapipe').resolve()
    if (LEGACY / WASM).is_file():
        assert (LEGACY / WASM).samefile(ARCHIVE / WASM)
    monkeypatch.setenv('SLBRIDGE_LEARNING_DEMO_HTML', str(LEGACY / PAGE))
    app = FastAPI()
    mount_communication_routes(app, None)
    with TestClient(app) as client:
        assert client.get('/learning-demo/').content == (ARCHIVE / PAGE).read_bytes()
        expected = 200 if (LEGACY / WASM).is_file() else 404
        assert client.get('/learning-demo/' + WASM).status_code == expected
