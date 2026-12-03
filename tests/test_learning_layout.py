from hashlib import sha256
from pathlib import Path
import json
import subprocess
import sys
from zipfile import ZipFile

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest


REPO = Path(__file__).resolve().parents[1]
OLD = REPO / 'docs/product-prototype/SignBridge_Bilingual_Preview'


@pytest.mark.parametrize('entrypoint', [
    OLD / 'prepare.py',
    OLD / 'serve.py',
    REPO / 'prototypes/learning/prepare.py',
    REPO / 'prototypes/learning/serve.py',
])
def test_cli_help_from_another_working_directory(entrypoint, tmp_path):
    result = subprocess.run(
        [sys.executable, str(entrypoint), '--help'], cwd=tmp_path,
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert '--project-root' in result.stdout
    assert '--output-dir' in result.stdout


def test_learning_paths_use_canonical_source_and_separate_publish_directory():
    from prototypes.learning.paths import LearningPaths

    paths = LearningPaths(project_root=REPO)
    assert paths.output_dir == REPO / 'artifacts/learning-preview'
    assert paths.chapter_html == REPO / 'prototypes/learning/sources/csl-eight-chapters/SignBridge_Journey_8Chapters.html'
    assert paths.chapter_html.is_file()
    assert (paths.frontend_dir / 'libras-world.json').is_file()
    assert (paths.frontend_dir / 'assets/libras-world/street.webp').is_file()
    assert (OLD / 'followalong-live.mjs').samefile(paths.frontend_dir / 'followalong-live.mjs')


def test_publish_copies_shared_browser_asset_from_canonical_source(tmp_path):
    from prototypes.learning.paths import LearningPaths
    from prototypes.learning.prepare import copy_frontend

    paths = LearningPaths(project_root=REPO, output_dir=tmp_path / 'published')
    copied = copy_frontend(paths)
    output = paths.output_dir / 'assets/practice/realtime-client.mjs'
    owner = REPO / 'slbridge/web/communication/realtime-client.mjs'
    assert 'assets/practice/realtime-client.mjs' in copied
    assert output.read_bytes() == owner.read_bytes()
    assert not output.is_symlink()
    assert (paths.output_dir / 'followalong-live.mjs').is_file()



def test_public_libras_classes_build_without_reference_archive(tmp_path):
    from prototypes.learning.paths import LearningPaths
    from prototypes.learning.prepare import prepare_libras

    public_metadata = (REPO / 'libras-course/build_data.json').read_bytes()
    source = json.loads(public_metadata)
    assert set(source) == {'classes'}
    assert len(source['classes']) == 12
    assert all(set(entry) == {'id', 'portuguese', 'chinese'} for entry in source['classes'])
    paths = LearningPaths(project_root=tmp_path)
    paths.libras_course_dir.mkdir()
    (paths.libras_course_dir / 'build_data.json').write_bytes(public_metadata)

    words = prepare_libras(paths)

    assert len(words) == 12
    assert {'id': 2, 'pt': 'Sim', 'zh': '是／对'} in words
    assert all('sample' not in word for word in words)


def test_approved_libras_reference_metadata_works_with_default_zip(tmp_path):
    from prototypes.learning.paths import LearningPaths
    from prototypes.learning.prepare import prepare_libras

    paths = LearningPaths(project_root=tmp_path)
    paths.libras_course_dir.mkdir()
    classes = [{'id': 'item:2', 'portuguese': 'Sim', 'chinese': '是／对'}]
    (paths.libras_course_dir / 'build_data.json').write_text(json.dumps({'classes': classes}))
    sample = b'test video avc1 moov'
    digest = sha256(sample).hexdigest()
    (paths.libras_course_dir / 'build_data.local.json').write_text(json.dumps({'classes': classes, 'videos': [{
        '条目ID': 'item:2', '样本ID': 'fixture', '训练视频包内路径': 'fixture.mp4',
        '原始来源路径': 'fixture-source.mp4', 'SHA256': digest,
    }]}))
    with ZipFile(paths.libras_archive, 'w') as archive:
        archive.writestr('fixture.mp4', sample)

    words = prepare_libras(paths)

    assert words == [{'id': 2, 'pt': 'Sim', 'zh': '是／对', 'sample': {
        'member': 'fixture.mp4', 'sha256': digest, 'id': 'fixture', 'source': 'fixture-source.mp4',
    }}]
    paths.libras_archive.unlink()
    assert prepare_libras(paths) == [{'id': 2, 'pt': 'Sim', 'zh': '是／对'}]


def test_serve_reads_explicit_output_and_project_resources(tmp_path):
    from prototypes.learning.paths import LearningPaths
    from prototypes.learning.serve import create_app

    paths = LearningPaths(project_root=tmp_path / 'repo', output_dir=tmp_path / 'release')
    paths.output_dir.joinpath('assets').mkdir(parents=True)
    paths.output_dir.joinpath('index.html').write_text('<title>Explicit release</title>')
    paths.output_dir.joinpath('assets/csl-presentation.json').write_text('{"avatar":"avatar.glb"}')
    sample = b'sample reference fixture'
    paths.output_dir.joinpath('assets/libras-sources.json').write_text(json.dumps({
        '12': {'member': 'sample.mp4', 'sha256': sha256(sample).hexdigest()},
    }))
    paths.libras_archive.parent.mkdir(parents=True)
    with ZipFile(paths.libras_archive, 'w') as archive:
        archive.writestr('sample.mp4', sample)
    paths.mediapipe_dir.mkdir(parents=True)
    paths.mediapipe_dir.joinpath('test.mjs').write_text('export const fixture = true;')
    closed = []

    class Inference:
        def status(self):
            return {'ready': True, 'fixture': True}

        def close(self):
            closed.append(True)

    async def inference_factory(configured_paths):
        assert configured_paths == paths
        return Inference()

    with TestClient(create_app(paths, inference_factory=inference_factory)) as client:
        assert 'Explicit release' in client.get('/').text
        assert client.get('/v1/animation/presentation').json() == {'avatar': 'avatar.glb'}
        assert client.get('/v3/realtime').json() == {'ready': True, 'fixture': True}
        assert client.get('/vendor/mediapipe/test.mjs').headers['content-type'].startswith('text/javascript')
        assert client.get('/local/reference-videos').json() == {'libras': [12]}
        assert client.get('/local/libras-video/12').content == sample
        assert client.get('/local/libras-video/13').status_code == 404
    assert closed == [True]


def test_candidate_env_is_relative_to_cwd_with_explicit_worker_paths(tmp_path, monkeypatch):
    from prototypes.learning.libras_live import make_libras_live_router
    from prototypes.learning.paths import LearningPaths

    repo = tmp_path / 'repo'
    repo.mkdir()
    bundle = tmp_path / 'test bundle'
    worker = tmp_path / 'test-python'
    candidate = tmp_path / 'candidate'
    worker.write_text(
        f'#!{sys.executable}\n'
        'import json, sys\n'
        f'assert sys.argv[2:] == {["--worker", str(bundle), "--project-root", str(repo), "--candidate", str(candidate)]!r}\n'
        "print(json.dumps(dict(status='ready', model_id='libras-pose-ridge-candidate-20261202', "
        "labels=[dict(id='item:9', referenceId=9, text='Nove')])), flush=True)\n"
        'sys.stdin.read()\n'
    )
    worker.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('SIGNBRIDGE_PREVIEW_LIBRAS_CANDIDATE', 'candidate')
    paths = LearningPaths(project_root=repo, libras_bundle=bundle, libras_python=worker)
    app = FastAPI()
    app.include_router(make_libras_live_router(paths=paths))
    with TestClient(app) as client:
        result = client.get('/local/libras-live').json()
    assert result['available']
    assert result['labels'] == [{'id': 'item:9', 'referenceId': 9, 'text': 'Nove'}]


def test_worker_cli_candidate_is_relative_to_cwd(tmp_path, monkeypatch):
    from prototypes.learning import libras_live

    repo = tmp_path / 'repo'
    calls = []

    def run_worker(model, candidate, *, project_root):
        calls.append((model, candidate, project_root))

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(libras_live, '_work', run_worker)
    libras_live.main(['--worker', 'model', '--candidate', 'candidate', '--project-root', str(repo)])
    assert calls == [(tmp_path / 'model', tmp_path / 'candidate', repo)]
