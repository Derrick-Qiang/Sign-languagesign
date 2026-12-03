import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'artifacts/linux-runtime'
ARCHIVE = Path('assets/action_archive/signbridge-chrome-extension-motion-demo-20261022.zip')


def test_product_factory_mounts_routes_without_optional_services(tmp_path, monkeypatch):
    from slbridge.product.app import build_app

    project_root = tmp_path / 'checkout'
    archive = project_root / ARCHIVE
    archive.parent.mkdir(parents=True)
    archive.symlink_to(ROOT / ARCHIVE)

    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.delenv('SLBRIDGE_COMPARE_MOTION_ROOT', raising=False)

    with TestClient(build_app(project_root=project_root)) as client:
        home = client.get('/', follow_redirects=False)
        assert home.status_code == 307
        assert home.headers['location'] == '/communicate/'
        assert client.get('/communicate/').status_code == 200
        assert client.get('/v1/animation/assets').json()['assets']
        assert client.get('/v1/animation/corpus').json()['enabled'] is False
        assert client.get('/v1/animation/generation').json()['enabled'] is False
        assert client.get('/v1/animation/composition').json()['enabled'] is False
        assert client.get('/v1/communication/recognition').json()['reason'] == 'not_configured'
        review = client.get('/v1/review/datasets').json()
        assert review['enabled'] is True
        assert review['datasets']
        assert all(not dataset['available'] for dataset in review['datasets'])


def test_legacy_build_app_keeps_existing_arguments_and_forwards_to_product():
    from slbridge.product.app import build_app

    script = RUNTIME / 'server.py'
    if not script.is_file():
        pytest.skip('Local runtime compatibility script is absent from this checkout')
    spec = importlib.util.spec_from_file_location('legacy_product_server', script)
    legacy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(legacy)
    assert legacy.build_app is build_app
    with pytest.raises(ValueError, match='loopback'):
        build_app('http://192.0.2.1:8878', None, None, None, None, None, None,
                  ROOT / 'missing-generation.json', ROOT / 'missing-composition.json')


@pytest.mark.parametrize('entrypoint', [
    ('-m', 'slbridge.product.cli'),
    (str(RUNTIME / 'server.py'),),
])
@pytest.mark.parametrize('options', [(), ('--pr', 'ignored')], ids=['help', 'presentation-abbreviation'])
def test_product_cli_help_from_outside_checkout(tmp_path, entrypoint, options):
    env = dict(os.environ)
    env.pop('PYTHONPATH', None)
    if entrypoint[0] == '-m':
        env['PYTHONPATH'] = str(ROOT)
    elif not Path(entrypoint[0]).is_file():
        pytest.skip('Local runtime compatibility script is absent from this checkout')
    result = subprocess.run([sys.executable, *entrypoint, *options, '--help'], cwd=tmp_path, env=env,
                            capture_output=True, text=True, check=False, timeout=10)
    assert result.returncode == 0, result.stderr
    for option in ('--host', '--port', '--recognition-url', '--ffmpeg', '--presentation',
                   '--review-artifacts-root', '--review-marks-path',
                   '--review-video-cache-dir', '--corpus', '--ssl-certfile', '--ssl-keyfile'):
        assert option in result.stdout
    if entrypoint[0] == '-m':
        assert '--project-root' in result.stdout


def test_product_cli_rejects_unpaired_tls_options(capsys):
    from slbridge.product.cli import main

    with pytest.raises(SystemExit) as error:
        main(['--ssl-certfile', 'cert.pem'])
    assert error.value.code == 2
    assert 'must be provided together' in capsys.readouterr().err


def test_manager_status_reads_default_checkout_runtime_dir(tmp_path, monkeypatch, capsys):
    from scripts.runtime.manage_linux import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, 'platform', 'linux')
    profile = RUNTIME / 'profile.json'
    read_text = Path.read_text

    def read_fixture(path, *args, **kwargs):
        if path == profile:
            return json.dumps({'url': 'http://127.0.0.1:8879', 'services': {}})
        if path == RUNTIME / 'runtime-state.json':
            return '{}'
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'read_text', read_fixture)
    main(['status'])
    assert capsys.readouterr().out == 'http://127.0.0.1:8879\n'


def test_manager_status_can_read_explicit_runtime_dir(tmp_path, monkeypatch, capsys):
    from scripts.runtime.manage_linux import main

    monkeypatch.setattr(sys, 'platform', 'linux')
    runtime_dir = tmp_path / 'runtime'
    runtime_dir.mkdir()
    (runtime_dir / 'profile.json').write_text(
        json.dumps({'url': 'http://127.0.0.1:9000', 'services': {}}))
    main(['status'], runtime_dir=runtime_dir)
    assert capsys.readouterr().out == 'http://127.0.0.1:9000\n'


@pytest.mark.parametrize('action', ['start', 'stop', 'restart'])
def test_manager_refuses_non_linux_before_reading_runtime(tmp_path, monkeypatch, action):
    from scripts.runtime.manage_linux import main

    monkeypatch.setattr(sys, 'platform', 'darwin')
    runtime_dir = tmp_path / 'missing-runtime'
    with pytest.raises(SystemExit, match='Linux'):
        main([action], runtime_dir=runtime_dir)
    assert not runtime_dir.exists()


@pytest.mark.parametrize('script', [
    RUNTIME / 'manage.py',
    ROOT / 'scripts/runtime/manage_linux.py',
])
def test_manager_help_from_outside_checkout(tmp_path, script):
    if script.parent == RUNTIME and not script.is_file():
        pytest.skip('Local runtime compatibility script is absent from this checkout')
    env = dict(os.environ)
    env.pop('PYTHONPATH', None)
    result = subprocess.run([sys.executable, str(script), '--help'], cwd=tmp_path,
                            env=env, capture_output=True, text=True, check=False, timeout=10)
    assert result.returncode == 0, result.stderr
    assert '--service' in result.stdout
    assert '{start,status,stop,restart}' in result.stdout
