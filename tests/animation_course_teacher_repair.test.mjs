import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createHumanoidRig } from '../slbridge/web/animation/rig.js';
import { createT08Retarget } from '../slbridge/web/animation/retarget.js';
import { selectContactTrack } from '../slbridge/web/animation/body-clearance.js';

const avatarSha = '535fc9ab96ec3d837e2568817abc41d593fac1c4fcad8565b45b29c5f4472f5e';
const motionSha = 'd3fba37bba2dcc21987744466923d22856df41134516c24f3aa0a9c2955a109f';
const stabilization = 'quaternion-temporal-adaptive-v1';

function teacherClip() {
  return {
    id: 'words-fb8404d6bc2a7ef11a630e1b',
    source_kind: 'retrieved_word_composition',
    fps: 30,
    frames: 35,
    poses: Array.from({ length: 35 }, () => []),
  };
}

test('teacher contact calibration introduces a gradual right-wrist correction', () => {
  const track = selectContactTrack(teacherClip(), motionSha, stabilization, avatarSha);
  assert.equal(track?.id, 'v14a-csl-teacher-contact-v1');
  assert.equal(track.frames.length, 35);
  assert.equal(track.frames[0], null);
  assert.equal(track.frames.at(-1)?.right, undefined);
  assert.deepEqual(track.frames[24].right, { offset: [0, 0, 0.01] });

  const offsets = track.frames.map(frame => frame?.right?.offset[2] ?? 0);
  for (let i = 1; i < offsets.length; i++) {
    assert.ok(Math.abs(offsets[i] - offsets[i - 1]) <= 0.003);
  }
});

test('teacher calibration applies only to the exact source, timing, stabilization and avatar', () => {
  const clip = teacherClip();
  for (const [input, digest, profile, avatar] of [
    [{ ...clip, id: 'different' }, motionSha, stabilization, avatarSha],
    [{ ...clip, source_kind: 'corpus' }, motionSha, stabilization, avatarSha],
    [{ ...clip, fps: 25 }, motionSha, stabilization, avatarSha],
    [{ ...clip, poses: clip.poses.slice(1) }, motionSha, stabilization, avatarSha],
    [clip, 'different', stabilization, avatarSha],
    [clip, motionSha, 'different', avatarSha],
    [clip, motionSha, stabilization, 'different'],
    [clip, motionSha, stabilization, undefined],
  ]) {
    assert.equal(selectContactTrack(input, digest, profile, avatar), null);
  }
});


test('teacher terminal hand correction stays in the selected word and is bounded', () => {
  const track = selectContactTrack(teacherClip(), motionSha, stabilization, avatarSha);
  assert.ok(track.frames.slice(0, 30).every(frame => !frame?.fingers));
  const last = track.frames.at(-1).fingers;
  assert.deepEqual(Object.keys(last).sort(), [
    'leftIndexProximal', 'leftLittleProximal', 'leftMiddleProximal', 'leftRingProximal',
    'rightIndexProximal', 'rightMiddleProximal',
  ]);
  for (const joint of Object.keys(last)) {
    const norms = track.frames.slice(29).map(frame => Math.hypot(...(frame?.fingers?.[joint] ?? [0, 0, 0])));
    assert.ok(norms.at(-1) > 0 && norms.at(-1) <= (15.00001 * Math.PI) / 180);
    assert.deepEqual(norms, [...norms].sort((a, b) => a - b));
  }
});

test('teacher bends the verified out-of-frame wrist without changing earlier or right-hand keys', () => {
  const clip = teacherClip();
  const before = selectContactTrack(clip, motionSha, stabilization, avatarSha);
  const resting = {weight: .1, full_arm: false, pose: Array.from({length: 18}, () => [0, 0, 0])};
  const repair = {
    id: 'v14a-csl-course-calibration-v1',
    motion_sha256: motionSha,
    clip_id: clip.id,
    avatar_sha256: avatarSha,
    fps: clip.fps,
    frames: Array(35).fill(null),
    left_rest: [...Array(32).fill(null), resting, resting, resting],
  };
  const reviewed = selectContactTrack(clip, motionSha, stabilization, avatarSha, repair);

  assert.deepEqual(reviewed.frames.slice(0, 32), before.frames.slice(0, 32));
  for (let i = 32; i <= 34; i++) {
    assert.deepEqual(reviewed.frames[i].right, before.frames[i].right);
    assert.deepEqual(reviewed.frames[i].fingers, before.frames[i].fingers);
  }
  assert.equal(reviewed.frames[34].left.bend.limit, 34 * Math.PI / 180);
  assert.ok(Math.abs(reviewed.frames[34].left.forearmTwistShare - .84) < 1e-12);
});

const build = process.env.ANIMATION_COURSE_BUILD_DIR;
test('teacher playback corrects the left wrist throughout the final words', { skip: !build }, async () => {
  const THREE = await import(pathToFileURL(join(build, 'animation/vendor/three.module.js')));
  const { GLTFLoader } = await import(pathToFileURL(join(build, 'animation/vendor/jsm/loaders/GLTFLoader.js')));
  const manifest = JSON.parse(await readFile(join(build, 'assets/csl-presentation.json'), 'utf8'));
  const data = JSON.parse(await readFile(join(build, 'assets/csl-motions/S000009.json'), 'utf8'));
  const source = JSON.stringify(data);
  const loader = new GLTFLoader();
  loader.register(parser => {
    parser.loadTexture = () => Promise.resolve(new THREE.Texture());
    return { name: 'CPU_TEXTURE_STUB' };
  });
  const bytes = await readFile(join(build, 'animation/presentation', manifest.avatar));
  const model = (await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length), '')).scene;
  const rig = createHumanoidRig(model, manifest.rig_profile, { avatarSha256: manifest.avatar_sha256 });
  const mapper = createT08Retarget(rig, model, data, { wristAnchor: manifest.wrist_anchor });
  const repaired = mapper.compile(data.clip, {
    stabilize: true, stabilizationProfile: stabilization, positionConstraints: true, bodyClearance: true,
  });
  const point = name => rig.bones[name].getWorldPosition(new THREE.Vector3());
  let max = 0;
  for (let sample = 21 * 8; sample <= (repaired.length - 1) * 8; sample++) {
    const current = sample / 8;
    const key = Math.floor(current);
    rig.interpolate(repaired[key], repaired[Math.min(key + 1, repaired.length - 1)], current - key);
    const wrist = point('leftHand');
    const direction = point('leftMiddleProximal').sub(wrist);
    const forearm = wrist.sub(point('leftLowerArm'));
    max = Math.max(max, direction.angleTo(forearm) * 180 / Math.PI);
  }
  assert.ok(max <= 75, `left wrist still bends ${max.toFixed(1)} degrees during playback`);
  const wristBone = rig.bones.leftHand;
  const wrist = point('leftHand');
  const forearm = wrist.clone().sub(point('leftLowerArm')).normalize();
  const endingBend = point('leftMiddleProximal').sub(wrist).angleTo(forearm) * 180 / Math.PI;
  const expected = wristBone.parent.getWorldQuaternion(new THREE.Quaternion()).multiply(rig.rest.leftHand.quaternion);
  const relative = wristBone.getWorldQuaternion(new THREE.Quaternion()).multiply(expected.invert());
  const axial = forearm.dot(new THREE.Vector3(relative.x, relative.y, relative.z));
  const wristTwist = 2 * Math.atan2(Math.abs(axial), Math.abs(relative.w)) * 180 / Math.PI;
  assert.ok(endingBend <= 51, `left wrist ends at a ${endingBend.toFixed(1)} degree bend`);
  assert.ok(wristTwist <= 35, `left wrist still carries ${wristTwist.toFixed(1)} degrees of axial twist`);
  assert.equal(JSON.stringify(data), source);
});
