"""Where the pose stream breaks on avatar frames (first diagnostic step of the avatar plan).

For every archive clip the production ``MotionStage`` is asked where its own joints land
in the rendered image (true joint projected through the render camera) at sampled frames.
The same frames are decoded from the rendered clips and passed through the RTMPose
wholebody model the recogniser uses; the two are compared in units of the avatar's own
shoulder width.  Human training clips go through the same estimator as a confidence and
hand-size reference.  They have no true joints, so no error is computed for them.

This measures the estimator on avatar imagery.  It says nothing about whether the source
motion is correct sign language, and it does not touch model weights or product code.
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
from collections import Counter, defaultdict
import asyncio
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

ROOT = REPO_ROOT
from scripts.diagnostics.validate_realtime_pipeline import read, save
from scripts.animation.evaluate_avatar_motion_linux import (
    Browser, CHROME, CHROME_ENV, CHROME_FLAGS, BLANK_PAGE_URL, PAGE_HTML, INIT_SCRIPT, PRODUCT, SAMPLE_FPS)
from scripts.evaluate_train_accuracy_linux import _p

STRIDE = 3
RTMLIB_CACHE = ROOT / 'models/uni-sign/rtmlib-cache'
# Rig bone -> COCO-WholeBody index of the corresponding joint; "left" is the person's own left.
# Body: 5/6 shoulders, 7/8 elbows, 9/10 wrists. Hands: left 91-111, right 112-132; point 0 is the
# wrist reference and each finger then runs root to tip (thumb 1-4, index 5-8, ...). That order was
# verified on the estimates themselves (distance from point 0 grows along every finger).
JOINTS = {
    'leftUpperArm': 5, 'rightUpperArm': 6, 'leftLowerArm': 7, 'rightLowerArm': 8,
    'leftHand': 9, 'rightHand': 10,
    'leftThumbProximal': 93, 'rightThumbProximal': 114,
    'leftThumbDistal': 94, 'rightThumbDistal': 115,
    'leftIndexIntermediate': 97, 'rightIndexIntermediate': 118,
    'leftIndexDistal': 98, 'rightIndexDistal': 119,
}
HAND_RANGE = {'left': range(91, 112), 'right': range(112, 133)}

PROJECT_SCRIPT = """(async () => {
  const id = %s, sourceSha = %s, stride = %d, names = %s;
  const stage = window.__avatarStage, THREE = window.__avatarThree;
  const response = await fetch('/v1/animation/motions/' + encodeURIComponent(id));
  if (!response.ok) throw new Error('motion request failed: ' + response.status);
  const bundle = await response.json();
  if (!(await stage.loadMotion(bundle, id, () => true, sourceSha))) throw new Error('loadMotion refused');
  stage.pause();
  const canvas = stage.renderer.domElement, W = canvas.width, H = canvas.height, rows = [];
  for (let i = 0, k = 0; i < Math.round(stage.clock.duration * %d); i += stride, k++) {
    stage.seek(i / %d);
    const row = {};
    for (const name of names) {
      const p = stage.rig.bones[name].getWorldPosition(new THREE.Vector3()).project(stage.camera);
      row[name] = [(p.x + 1) / 2 * W, (1 - p.y) / 2 * H];
    }
    rows.push(row);
  }
  stage.stop();
  return JSON.stringify({canvas: [W, H], stride, rows});
})()"""


async def project(output):
    """True joint image positions for every archive clip, from the production stage."""
    import httpx
    async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
        assets = (await client.get(PRODUCT + '/v1/animation/assets')).json()['assets']
    (output / 'true-joints').mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='slbridge-joint-probe-') as directory:
        process = subprocess.Popen(
            [CHROME, '--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + directory,
             '--window-size=800,600', *CHROME_FLAGS, 'about:blank'],
            env={**os.environ, **CHROME_ENV}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            from pathlib import Path as _P
            port_file = _P(directory) / 'DevToolsActivePort'
            for _ in range(200):
                if port_file.exists():
                    break
                await asyncio.sleep(.1)
            port = int(port_file.read_text().splitlines()[0])

            async def on_event(event):
                return None

            async with Browser(port, on_event) as browser:
                await browser.call('Page.navigate', url=BLANK_PAGE_URL)
                for _ in range(100):
                    if await browser.value("document.readyState") == 'complete':
                        break
                    await asyncio.sleep(.1)
                await browser.value(
                    "(() => { document.open(); document.write(%s); document.close(); return 'replaced'; })()"
                    % json.dumps(PAGE_HTML))
                state = json.loads(await browser.value(INIT_SCRIPT))
                names = list(JOINTS)
                missing = json.loads(await browser.value(
                    "JSON.stringify(%s.filter(n => !window.__avatarStage.rig.bones[n]))" % json.dumps(names)))
                if missing:
                    raise RuntimeError(f'rig has no bone named {missing}')
                save(output / 'browser.json', dict(renderer=state['renderer'], canvas=state['canvas'],
                                                  bones=names, stride=STRIDE))
                for index, asset in enumerate(sorted(assets, key=lambda a: a['id'])):
                    target = output / 'true-joints' / f"{asset['id']}.json"
                    if target.exists():
                        continue
                    result = json.loads(await browser.value(PROJECT_SCRIPT % (
                        json.dumps(asset['id']), json.dumps(asset['sha256']), STRIDE, json.dumps(names),
                        SAMPLE_FPS, SAMPLE_FPS)))
                    result['frames'] = round(asset['duration'] * SAMPLE_FPS)
                    save(target, result)
                    print(json.dumps(dict(projected=asset['id'], sampled=len(result['rows']))), flush=True)
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except Exception:
                process.kill()


def _estimator():
    os.environ['TORCH_HOME'] = str(RTMLIB_CACHE)  # the service does the same before importing rtmlib
    try:
        import torch  # noqa: F401  loads the CUDA/cuDNN libraries ONNX Runtime needs; without it the
        # provider silently falls back to CPU (about 5x slower; keypoints differ by a median 0.009 px)
    except ImportError:
        pass
    from rtmlib import Wholebody
    return Wholebody(to_openpose=False, mode='lightweight', backend='onnxruntime', device='cuda')


def _providers(estimator):
    def find(model):
        for name in dir(model):
            if hasattr(getattr(model, name), 'get_providers'):
                return getattr(model, name).get_providers()
        return None
    return dict(detector=find(estimator.det_model), pose=find(estimator.pose_model))


def _frames(path, wanted):
    import cv2
    capture = cv2.VideoCapture(str(path)); frames = {}; index = 0
    try:
        while index <= max(wanted):
            ok, frame = capture.read()
            if not ok:
                break
            if index in wanted:
                frames[index] = frame
            index += 1
    finally:
        capture.release()
    return frames


def _person(estimator, image):
    keypoints, scores = estimator(image)
    if keypoints.shape[0] != 1:
        return None, None
    return keypoints[0], scores[0]


def _collect(output, human_manifest):
    """Run the estimator once and keep every raw comparison on disk before any summary."""
    import math
    estimator = _estimator()
    manifest = read(output.parent / 'manifest.json')
    clips = {s['sample_id']: s for s in manifest['samples'] if s['kind'] == 'avatar'}
    raw = dict(bones=list(JOINTS), frames=[], clips=[])
    for sample_id, sample in sorted(clips.items()):
        truth = read(output / 'true-joints' / f'{sample_id}.json')
        indices = [k * truth['stride'] for k in range(len(truth['rows']))]
        frames = _frames(sample['video'], set(indices))
        found = 0
        for k, index in enumerate(indices):
            if index not in frames:
                continue
            points, scores = _person(estimator, frames[index])
            if points is None:
                continue
            found += 1
            row = truth['rows'][k]
            width = math.dist(row['leftUpperArm'], row['rightUpperArm'])
            record = dict(sample_id=sample_id, width=width,
                          hand_px=math.dist(row['leftHand'], row['leftIndexIntermediate']),
                          true={name: [round(v, 3) for v in row[name]] for name in JOINTS},
                          estimated={name: [round(float(v), 3) for v in points[c]] for name, c in JOINTS.items()},
                          score={name: round(float(scores[c]), 4) for name, c in JOINTS.items()},
                          hand={side: [[round(float(v), 3) for v in points[c]] for c in HAND_RANGE[side]]
                                for side in HAND_RANGE},
                          opposite={side: [round(float(v), 3) for v in points[JOINTS['rightHand' if side == 'leftHand' else 'leftHand']]]
                                    for side in ('leftHand', 'rightHand')})
            raw['frames'].append(record)
        ys = [y for row in truth['rows'] for _, y in row.values()]
        raw['clips'].append(dict(sample_id=sample_id, sampled=len(indices), person_found=found,
                                 joint_vertical_extent=(max(ys) - min(ys)) / truth['canvas'][1]))
        print(json.dumps(dict(compared=sample_id, frames=len(indices), person_found=found)), flush=True)
    save(output / 'raw-avatar.json', raw)

    human = dict(frames=0, person_found=0, hand_px=[], shoulder_px=[], score={name: [] for name in JOINTS})
    for sample in human_manifest['samples']:
        if sample['kind'] != 'positive':
            continue
        wanted = {round(k * (sample['frames'] - 1) / 4) for k in range(5)}
        for frame in _frames(sample['video'], wanted).values():
            human['frames'] += 1
            points, scores = _person(estimator, frame)
            if points is None:
                continue
            human['person_found'] += 1
            human['hand_px'].append(round(math.dist(tuple(points[9]), tuple(points[97])), 3))
            human['shoulder_px'].append(round(math.dist(tuple(points[5]), tuple(points[6])), 3))
            for name, coco in JOINTS.items():
                human['score'][name].append(round(float(scores[coco]), 4))
    save(output / 'raw-human.json', human)


def _spread(values):
    """Median, P90 and P99 with full precision (the latency helper elsewhere rounds to 0.1)."""
    import numpy as np
    values = [v for v in values if v is not None]
    if not values:
        return None
    return dict(n=len(values), median=round(float(np.median(values)), 4), p90=round(float(np.percentile(values, 90)), 4),
                p99=round(float(np.percentile(values, 99)), 4))


def _summarize(output):
    raw = read(output / 'raw-avatar.json'); human = read(output / 'raw-human.json')
    bones = raw['bones']
    errors = {name: [] for name in bones}; bias = {name: [] for name in bones}; score = {name: [] for name in bones}
    cross = {side: [] for side in ('leftHand', 'rightHand')}; wrist_per_clip = defaultdict(list)
    width_px = []; hand_px = []; hand_distances = {'left': [[] for _ in range(21)], 'right': [[] for _ in range(21)]}

    def estimated_of(record, name):
        # Finger joints are read from the complete saved hand, so the summary follows JOINTS
        # even if the raw file was collected with another finger mapping.
        coco = JOINTS[name]
        if coco < 91:
            return record['estimated'][name]
        side, base = ('left', 91) if coco < 112 else ('right', 112)
        return record['hand'][side][coco - base]

    for record in raw['frames']:
        width = record['width']; width_px.append(width); hand_px.append(record['hand_px'])
        for name in bones:
            tx, ty = record['true'][name]; ex, ey = estimated_of(record, name)
            errors[name].append(math.dist((tx, ty), (ex, ey)) / width)
            bias[name].append(((ex - tx) / width, (ey - ty) / width))
            # Confidence of a finger point was not saved per point; only body joints keep theirs.
            if JOINTS[name] < 91:
                score[name].append(record['score'][name])
        for side in cross:
            cross[side].append(math.dist(record['true'][side], record['opposite'][side]) / width)
        wrist_per_clip[record['sample_id']].append((errors['leftHand'][-1] + errors['rightHand'][-1]) / 2)
        for side in ('left', 'right'):
            hand = record['hand'][side]
            for k in range(1, 21):
                hand_distances[side][k].append(math.dist(hand[0], hand[k]))
    # Hand point order check on medians over every frame: distance from point 0 grows root to tip.
    hand_order = dict(checked=0, consistent=0)
    for side in ('left', 'right'):
        medians = [statistics.median(hand_distances[side][k]) for k in range(1, 21)]
        for base in (1, 5, 9, 13, 17):
            hand_order['checked'] += 1
            hand_order['consistent'] += medians[base - 1:base + 3] == sorted(medians[base - 1:base + 3])
    clips = {c['sample_id']: c for c in raw['clips']}
    summary = dict(
        protocol='avatar_true_joint_vs_rtmpose_v2', stride=STRIDE,
        renderer=read(output / 'browser.json')['renderer'],
        input='rendered 512x512 frames, person detection on every frame, lightweight models as in the service',
        joints_compared=len(errors['leftHand']),
        frames_without_detected_person=sum(c['sampled'] - c['person_found'] for c in raw['clips']),
        hand_point_order_root_to_tip=hand_order,
        caveat='estimator accuracy on avatar imagery only; not motion or language correctness',
        avatar=dict(
            shoulder_width_px=_spread(width_px), wrist_to_index_pip_px=_spread(hand_px),
            joint_vertical_extent_fraction=_spread([c['joint_vertical_extent'] for c in raw['clips']]),
            error_shoulder_widths={name: _spread(values) for name, values in errors.items()},
            wrist_error_pixels=_spread([e * w for e, w in zip(errors['leftHand'], width_px)]),
            opposite_side_error_shoulder_widths={name: _spread(values) for name, values in cross.items()},
            bias_shoulder_widths={name: [round(statistics.fmean(b[0] for b in values), 4),
                                         round(statistics.fmean(b[1] for b in values), 4)]
                                  for name, values in bias.items()},
            estimator_score={name: round(statistics.fmean(values), 4) if values else None
                            for name, values in score.items()}),
        human=dict(
            frames=human['frames'], person_found=human['person_found'],
            wrist_to_index_pip_px=_spread(human['hand_px']), shoulder_width_px=_spread(human['shoulder_px']),
            estimator_score={name: round(statistics.fmean(values), 4) if values else None
                             for name, values in human['score'].items()}),
        per_clip=[dict(sample_id=sample_id, frames=len(values), person_found=clips[sample_id]['person_found'],
                       wrist_error_shoulder_widths_median=round(statistics.median(values), 4) if values else None)
                  for sample_id, values in sorted(wrist_per_clip.items())])
    save(output / 'summary.json', summary)
    print(json.dumps({k: v for k, v in summary.items() if k != 'per_clip'}, ensure_ascii=False), flush=True)


MOTION_POINTS = [5, 6, 9, 10, 97, 118]  # left/right shoulder, left/right wrist, left/right index PIP
MOTION_BONES = ['leftUpperArm', 'rightUpperArm', 'leftHand', 'rightHand',
                'leftIndexIntermediate', 'rightIndexIntermediate']


def _motion(output, human_manifest):
    """Per-frame joint speed of the avatar against human signers, in estimator keypoint space."""
    estimator = None
    target = output / 'raw-human-motion.json'
    if not target.exists():
        estimator = _estimator()
        rows = []
        for sample in human_manifest['samples']:
            if sample['kind'] != 'positive':
                continue
            for index, frame in _frames(sample['video'], set(range(0, sample['frames'], STRIDE))).items():
                points, _ = _person(estimator, frame)
                if points is None:
                    continue
                rows.append(dict(sample_id=sample['sample_id'], width=float(math.dist(points[5], points[6])),
                                 points=[[round(float(v), 3) for v in points[c]] for c in MOTION_POINTS]))
            print(json.dumps(dict(motion=sample['sample_id'])), flush=True)
        save(target, dict(stride=STRIDE, points=MOTION_POINTS, rows=rows))
    raw = read(output / 'raw-avatar.json')

    def speeds(records, position_of, width_of):
        out = {'wrist': [], 'index': []}; previous = None
        for record in records:
            points = position_of(record); width = width_of(record)
            if previous is not None and previous[0] == record['sample_id'] and width > 0:
                for slot, sides in (('wrist', (2, 3)), ('index', (4, 5))):
                    for side in sides:
                        out[slot].append(math.dist(previous[1][side], points[side]) / STRIDE / width)
            previous = (record['sample_id'], points)
        return out

    motion = dict(
        protocol='joint_speed_avatar_vs_human_v1', stride=STRIDE,
        unit='shoulder widths per frame between sampled frames 3 apart, both sides pooled',
        caveat='coarse smoothness comparison in estimator keypoint space across different content and '
               'signers; not a correctness measure. Estimated speeds carry estimator noise, the true '
               'speed of the avatar does not.',
        human_estimated={k: _spread(v) for k, v in speeds(
            read(target)['rows'], lambda r: r['points'], lambda r: r['width']).items()},
        avatar_estimated={k: _spread(v) for k, v in speeds(
            raw['frames'], lambda r: [r['estimated'][n] for n in MOTION_BONES], lambda r: r['width']).items()},
        avatar_true={k: _spread(v) for k, v in speeds(
            raw['frames'], lambda r: [r['true'][n] for n in MOTION_BONES], lambda r: r['width']).items()})
    save(output / 'summary-motion.json', motion)
    print(json.dumps(motion, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=['project', 'compare', 'summarize', 'motion'])
    parser.add_argument('--avatar', type=Path, default=ROOT / 'artifacts/avatar-accuracy-linux-20261123')
    parser.add_argument('--human', type=Path, default=ROOT / 'artifacts/train-accuracy-linux-20261123/manifest.json')
    args = parser.parse_args()
    target = (args.avatar / 'pose-estimation').resolve()
    if not target.is_relative_to(ROOT / 'artifacts'):
        parser.error('Use an artifact directory')
    target.mkdir(parents=True, exist_ok=True)
    if args.phase == 'project':
        asyncio.run(project(target))
    elif args.phase == 'compare':
        if (target / 'raw-avatar.json').exists() and (target / 'raw-human.json').exists():
            raise SystemExit('Raw comparisons already exist; run summarize or remove them first')
        _collect(target, read(args.human))
        _summarize(target)
    elif args.phase == 'summarize':
        _summarize(target)
    else:
        _motion(target, read(args.human))
