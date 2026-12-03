import assert from 'node:assert/strict';
import test from 'node:test';

import { COURSE_LEFT_REST_JOINTS, selectContactTrack } from '../slbridge/web/animation/body-clearance.js';

const avatar = '535fc9ab96ec3d837e2568817abc41d593fac1c4fcad8565b45b29c5f4472f5e';
const sha = '1'.repeat(64);
const profile = 'quaternion-temporal-adaptive-v1';
const clip = { id: 'words-01', source_kind: 'retrieved_word_composition', fps: 30, frames: 2, poses: [[], []] };
const calibration = {
  id: 'v14a-csl-course-calibration-v1',
  clip_id: clip.id,
  motion_sha256: sha,
  avatar_sha256: avatar,
  fps: 30,
  frames: [
    null,
    {
      left: {
        offset: [0, 0, 0.02],
        rotation: [0.1, 0, 0],
        bend: { start: 0.7, limit: 0.9, blend: 1 },
        forearmTwistShare: 0.8,
      },
      fingers: { rightIndexProximal: [0.15, 0, 0] },
    },
  ],
};

test('a frozen Chinese lesson can use its verified display corrections', () => {
  assert.equal(selectContactTrack(clip, sha, profile, avatar, calibration), calibration);
  const completeTake = { ...clip, source_kind: 'csl_video_aligned_take' };
  assert.equal(selectContactTrack(completeTake, sha, profile, avatar, calibration), calibration);
});

test('out-of-frame left-hand poses are tied to the same source and renderer', () => {
  const restFrame = { weight: 1, full_arm: false, pose: COURSE_LEFT_REST_JOINTS.map(() => [0, 0, 0]) };
  const rest = { ...calibration, frames: [null, null], left_rest: [null, restFrame] };
  assert.equal(selectContactTrack(clip, sha, profile, avatar, rest), rest);
  assert.equal(selectContactTrack(clip, 'f'.repeat(64), profile, avatar, rest), null);
  for (const left_rest of [[null], [null, { ...restFrame, weight: -1 }], [null, { ...restFrame, pose: [[0, 0, 0]] }]]) {
    assert.equal(selectContactTrack(clip, sha, profile, avatar, { ...rest, left_rest }), null);
  }
});

test('a correction for stale motion, timing, profile, or character is ignored', () => {
  assert.equal(selectContactTrack(clip, 'f'.repeat(64), profile, avatar, calibration), null);
  assert.equal(selectContactTrack(clip, sha, profile, 'wrong-avatar', calibration), null);
  assert.equal(selectContactTrack(clip, sha, 'different', avatar, calibration), null);
  assert.equal(selectContactTrack({ ...clip, fps: 25 }, sha, profile, avatar, calibration), null);
  assert.equal(selectContactTrack({ ...clip, frames: 3 }, sha, profile, avatar, calibration), null);
  assert.equal(selectContactTrack({ ...clip, id: 'unknown' }, sha, profile, avatar, calibration), null);
  assert.equal(selectContactTrack({ ...clip, source_kind: 'corpus' }, sha, profile, avatar, calibration), null);
});

test('invalid correction frames are rejected as a unit', () => {
  for (const frame of [
    { left: { offset: [0, NaN, 0] } },
    { right: { offset: [0.05, 0, 0.05] } },
    { left: { rotation: [0.3, 0.3, 0] } },
    { right: { bend: { start: 1, limit: 0.9, blend: 1 } } },
    { left: { forearmTwistShare: 1.1 } },
    { fingers: { rightShoulder: [0.1, 0, 0] } },
    { fingers: { rightIndexProximal: [0.4, 0.4, 0] } },
  ]) {
    assert.equal(selectContactTrack(clip, sha, profile, avatar, { ...calibration, frames: [null, frame] }), null);
  }
});
