from copy import deepcopy

import pytest


def test_calibration_is_bound_to_motion_and_does_not_change_the_source():
    from prototypes.learning.prepare import csl_display_repair

    motion = {
        'sha256': '1' * 64,
        'clip': {'id': 'words-01', 'fps': 30, 'frames': 2, 'poses': [[], []]},
    }
    avatar = '2' * 64
    frames = [None, {'left': {'offset': [0, 0, 0.02]}}]
    entry = {'id': 'words-01', 'fps': 30, 'frames': frames}
    source = deepcopy(motion)

    repair = csl_display_repair(motion, avatar, entry)
    assert motion == source
    assert repair == csl_display_repair(motion, avatar, deepcopy(entry))
    assert repair['motion_sha256'] == motion['sha256']
    assert repair['avatar_sha256'] == avatar
    assert repair['clip_id'] == motion['clip']['id']
    assert repair['frames'] == frames
    assert repair['sha256'] != csl_display_repair(motion, '3' * 64, entry)['sha256']
    assert repair['sha256'] != csl_display_repair(motion, avatar, {
        **entry, 'frames': [None, {'left': {'offset': [0, 0, 0.03]}}],
    })['sha256']


@pytest.mark.parametrize('replacement', [
    {'id': 'unknown'},
    {'fps': 25},
    {'frames': [None]},
    {'frames': [None, None]},
])
def test_build_rejects_misaligned_display_calibration(replacement):
    from prototypes.learning.prepare import csl_display_repair

    motion = {'sha256': '1' * 64, 'clip': {'id': 'words-01', 'fps': 30, 'frames': 2}}
    entry = {'id': 'words-01', 'fps': 30, 'frames': [None, {'left': {'offset': [0, 0, 0.02]}}]}
    with pytest.raises(ValueError, match='words-01'):
        csl_display_repair(motion, '2' * 64, {**entry, **replacement})
