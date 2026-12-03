from hashlib import sha256
import json

import pytest

from prototypes.learning.prepare import csl_complete_take
from slbridge.animation.word_composition import WordLibrary
from test_word_composition import word_bundle


def test_complete_take_replaces_one_gloss_with_full_video_timing(word_bundle):
    root, _ = word_bundle
    original = WordLibrary(root).compose('我', ['我'])['motion']
    source = {'video_file': 'S000002_P0000_T00', 'video_frame_range': [0, 39],
              'video_sha256': 'a' * 64, 'native_blob_sha256': 'b' * 64}
    take = {'base_motion_sha256': original['sha256'], 'source': source, 'fps': 30,
            'poses': [[[0.0, 0.0, 0.0] for _ in range(55)] for _ in range(39)]}
    raw = json.dumps(take).encode()
    replacement = csl_complete_take(original, raw, sha256(raw).hexdigest())
    clip = replacement['clip']
    assert clip['frames'] == 39 and clip['fps'] == 30
    assert clip['source_kind'] == 'csl_video_aligned_take'
    assert replacement['restJoints'] == original['restJoints']
    assert replacement['sha256'] != original['sha256']
    assert clip['composition']['items'][0]['gloss'] == '我'
    assert clip['composition']['items'][0]['output_frame_range'] == [0, 39]
    assert clip['composition']['items'][0]['source'] == source
    assert clip['composition']['source_frames_preserved'] is False
    assert original['clip']['frames'] != 39

    with pytest.raises(ValueError, match='complete CSL take'):
        csl_complete_take(original, raw, 'f' * 64)
    take['poses'].pop()
    short = json.dumps(take).encode()
    with pytest.raises(ValueError, match='complete CSL take'):
        csl_complete_take(original, short, sha256(short).hexdigest())
    take['source'] = {**source, 'video_frame_range': [0, 38]}
    take['base_motion_sha256'] = 'c' * 64
    raw = json.dumps(take).encode()
    with pytest.raises(ValueError, match='complete CSL take'):
        csl_complete_take(original, raw, sha256(raw).hexdigest())


def test_missing_local_complete_take_preserves_baseline_motion(word_bundle, tmp_path, monkeypatch):
    from prototypes.learning import prepare
    from prototypes.learning.paths import LearningPaths
    from slbridge.animation import presentation, registry

    root, _ = word_bundle
    motion = WordLibrary(root).compose('我', ['我'])['motion']
    avatar_sha256 = 'a' * 64

    class Assets:
        def catalog(self):
            return {'assets': {}, 'avatar': 'avatar.glb', 'avatar_sha256': avatar_sha256}

        def resource(self, name):
            return (name.encode(),)

    monkeypatch.setattr(registry, 'MotionRegistry', lambda *args: Assets())
    monkeypatch.setattr(presentation, 'PresentationBundle', lambda *args: Assets())
    monkeypatch.setattr(prepare, 'ANIMATION_FILES', ())
    paths = LearningPaths(project_root=tmp_path)
    paths.word_library_dir.parent.mkdir(parents=True)
    paths.word_library_dir.symlink_to(root, target_is_directory=True)
    paths.presentation_dir.mkdir(parents=True)
    (paths.presentation_dir / 'ATTRIBUTION.md').write_text('Test avatar')
    paths.csl_display_repairs.parent.mkdir(parents=True)
    local_take_digest = 'b' * 64
    local_motion_digest = 'c' * 64
    paths.csl_display_repairs.write_text(json.dumps({
        'avatar_sha256': avatar_sha256,
        'complete_takes': {'S000002': local_take_digest},
        'motions': {local_motion_digest: {'id': 'take-' + local_take_digest[:24]}},
    }))
    chapters = [{'lessons': [{'sentence_id': 'S000002', 'gloss': '我', 'sentence_zh': '我'}]}]

    index = prepare.prepare_csl(paths, chapters)

    assert index['S000002']['sha256'] == motion['sha256']
    assert 'displayRepairSha256' not in index['S000002']
    generated = json.loads((paths.output_dir / index['S000002']['path']).read_text())
    assert generated['clip'] == motion['clip']
