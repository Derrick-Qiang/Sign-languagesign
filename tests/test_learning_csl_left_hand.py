import math

import pytest

from prototypes.learning.csl_left_hand import LEFT_REST_JOINTS, build_left_rest_track


def unit(video_file, output):
    return {'source': {'video_file': video_file}, 'output_frame_range': output}


def evidence(video_file, output):
    return {'video_file': video_file, 'video_sha256': 'a' * 64, 'output_frames': output,
            'raw_frames': [10, 10 + output[1] - output[0]]}


def test_only_reviewed_keys_change_with_eased_boundary():
    poses = [[[0.0, 0.0, 0.0] for _ in range(55)] for _ in range(15)]
    clip = {'frames': len(poses), 'poses': poses,
            'composition': {'items': [unit('take-a', [0, 11]), unit('take-b', [13, 15])]}}
    rest = [[1.0, 0.0, 0.0] for _ in LEFT_REST_JOINTS]

    track = build_left_rest_track(clip, [evidence('take-a', [0, 8])], rest)

    assert track[0]['pose'][2] == pytest.approx([1, 0, 0])
    assert track[0]['pose'][:2] == poses[0][16:20:2]
    assert track[0]['full_arm'] is False
    assert 0 < track[7]['weight'] < track[6]['weight'] < track[5]['weight'] < track[4]['weight']
    assert track[8:] == [None] * 7
    assert poses == [[[0.0, 0.0, 0.0] for _ in range(55)] for _ in range(15)]


def test_rest_transition_does_not_flip_at_the_quaternion_sign_boundary():
    poses = [[[0, 0, 0] for _ in range(55)] for _ in range(8)]
    for joint in LEFT_REST_JOINTS:
        poses[3][joint] = [0, 0, math.radians(170)]
        poses[4][joint] = [0, 0, math.radians(-170)]
    clip = {'frames': len(poses), 'poses': poses,
            'composition': {'items': [unit('take-a', [0, 8])]}}
    track = build_left_rest_track(clip, [evidence('take-a', [3, 5])], [[0, 0, 0] for _ in LEFT_REST_JOINTS])

    start = track[3]['pose'][2][2]
    end = track[4]['pose'][2][2]
    assert abs(math.remainder(end - start, 2 * math.pi)) < math.radians(30)


def test_reviewed_window_fade_does_not_change_other_windows_or_reentry():
    clip = {'frames': 16, 'poses': [[[0, 0, 0] for _ in range(55)] for _ in range(16)],
            'composition': {'items': [unit('take-a', [0, 8]), unit('take-b', [10, 16])]}}
    neutral = [[1, 0, 0] for _ in LEFT_REST_JOINTS]
    first = evidence('take-a', [0, 8])
    second = evidence('take-b', [10, 13])
    original = build_left_rest_track(clip, [first, second], neutral)
    revised = build_left_rest_track(clip, [{**first, 'fade_frames': 4}, second], neutral)

    assert revised[4]['weight'] == 1
    assert revised[7]['weight'] == pytest.approx(.15625)
    assert revised[8:] == original[8:]
    assert revised[8:10] == [None, None]


@pytest.mark.parametrize('windows', [
    [evidence('different-take', [0, 8])],
    [evidence('take-a', [7, 14])],
    [evidence('take-a', [0, 6]), evidence('take-a', [4, 8])],
    [{**evidence('take-a', [0, 8]), 'video_sha256': 'bad'}],
    [{**evidence('take-a', [0, 8]), 'fade_frames': 0}],
])
def test_rejects_unbound_crossing_and_overlapping_evidence(windows):
    clip = {'frames': 15, 'poses': [[[0, 0, 0] for _ in range(55)]] * 15,
            'composition': {'items': [unit('take-a', [0, 11]), unit('take-b', [13, 15])]}}
    with pytest.raises(ValueError, match='left-hand visibility'):
        build_left_rest_track(clip, windows, [[1, 0, 0] for _ in LEFT_REST_JOINTS])
