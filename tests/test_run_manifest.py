import json

from slbridge import run_manifest as m


def test_manifest_records_config_and_checkpoint_fingerprints(tmp_path):
    slrt = type('SLRT', (), {'checkpoint_sha256': 'c' * 64})()
    config = type('Cfg', (), {'source_sha256': 'a' * 64,
                              'slrt_source_sha256': 'b' * 64, 'slrt': slrt})()
    checkpoint = tmp_path / 'w.pth'
    checkpoint.write_bytes(b'weights')
    manifest = m.collect_run_manifest(
        realtime_config=config, device='cpu',
        preprocessing='shared_rtmpose133_square320_ref512_v1',
        unisign_checkpoint=str(checkpoint))
    assert manifest['realtime_config_sha256'] == 'a' * 64
    assert manifest['slrt_config_sha256'] == 'b' * 64
    assert manifest['slrt_checkpoint_sha256'] == 'c' * 64
    assert manifest['device'] == 'cpu'
    assert manifest['protocol_version'] == 'csl-realtime-v1'
    assert manifest['schema_version'] == 1
    assert manifest['python_version']
    assert len(manifest['unisign_checkpoint_sha256']) == 64


def test_manifest_is_written_and_dirty_flag_is_boolean_or_none(tmp_path):
    path = tmp_path / 'sub' / 'run_manifest.json'
    manifest = m.collect_run_manifest(device='cpu')
    assert isinstance(manifest['git_dirty'], (bool, type(None)))
    assert manifest['build_id']
    written = m.write_run_manifest(path, manifest)
    assert written == path and path.is_file()
    reloaded = json.loads(path.read_text(encoding='utf-8'))
    assert reloaded['protocol_version'] == 'csl-realtime-v1'
    assert reloaded['build_id'] == manifest['build_id']


def test_missing_checkpoint_or_absent_repo_does_not_raise(tmp_path):
    manifest = m.collect_run_manifest(device='cpu',
                                      unisign_checkpoint=str(tmp_path / 'missing.pth'),
                                      repo_root=tmp_path)
    assert manifest['unisign_checkpoint_sha256'] is None
    assert manifest['git_commit'] is None
    assert manifest['git_dirty'] is None