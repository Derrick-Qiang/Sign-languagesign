"""Same-content comparison of human signers and the avatar.

For the 30 frozen train sentences that already have complete native motions, the human
video and the avatar performing that motion are compared in keypoint space:

* human: official crop of the raw video, RTMPose on every frame;
* avatar: the motion loaded in the production ``MotionStage`` and sampled at a fixed time
  step, with the stage's own joints projected into the image (true joints) and the rendered
  frame kept for the estimator and for recognition.

Positions are centred on the shoulder midpoint and divided by the shoulder width of the
same frame.  Three time alignments are reported side by side (linear start to end, the best
constant frame shift, and monotone dynamic time warping within a band), so a timing
difference can be told apart from a position difference.

This is a geometric diagnostic.  It does not say whether either performance is correct
sign language.
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import asyncio
import csv
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

import numpy as np

ROOT = REPO_ROOT
from scripts.diagnostics.validate_realtime_pipeline import one, read, save, sha
from scripts.validate_training_application import live_result, write_clip
from scripts.animation.evaluate_avatar_motion_linux import (
    Browser, CHROME, CHROME_FLAGS, CHROME_ENV, BLANK_PAGE_URL, PAGE_HTML, INIT_SCRIPT, _write_clip, LIVE_WS)
from scripts.evaluate_train_accuracy_linux import (
    ANNOTATIONS, POSE_ARCHIVE, VIDEOS, _runtime, _upload, crop_interval, _pose_members)
from scripts.animation.diagnose_avatar_pose_estimation import _estimator, _frames, _person, _providers

SOURCE = ROOT / 'artifacts/avatar-train-sentences-20261112'  # migrated frozen run, read only
# Windows pose estimates of the same human clips at nine frame numbers each (content identity check).
BOUND = ROOT / 'artifacts/avatar-retarget-iteration-20261112/poses-bound-v3'
SAMPLE_FPS = 30
PRE_ROLL, POST_ROLL = 6, 30   # 0.2 s before and 1.0 s after, as in the frozen run
JPEG_QUALITY = 0.92
SHIFT_SEARCH = 15
DTW_BAND = 0.2
# Source skeleton joints of the native motion: 16/17 shoulders, 18/19 elbows, 20/21 wrists,
# 26/41 index PIP, 25/40 index MCP (retarget.js `links`).
SOURCE_JOINTS = {'leftUpperArm': 16, 'rightUpperArm': 17, 'leftLowerArm': 18, 'rightLowerArm': 19,
                 'leftHand': 20, 'rightHand': 21, 'leftIndexIntermediate': 26, 'rightIndexIntermediate': 41,
                 'leftIndexProximal': 25, 'rightIndexProximal': 40}

# Rig bone -> COCO-WholeBody index; hands run root to tip (wrist 0, thumb 1-4, index 5-8).
JOINTS = {
    'leftUpperArm': 5, 'rightUpperArm': 6, 'leftLowerArm': 7, 'rightLowerArm': 8,
    'leftHand': 9, 'rightHand': 10,
    'leftThumbProximal': 93, 'rightThumbProximal': 114,
    'leftIndexProximal': 96, 'rightIndexProximal': 117,
    'leftIndexIntermediate': 97, 'rightIndexIntermediate': 118,
    'leftIndexDistal': 98, 'rightIndexDistal': 99,
}
WRISTS = ('leftHand', 'rightHand')
ELBOWS = ('leftLowerArm', 'rightLowerArm')
HAND_VECTOR = (('leftHand', 'leftIndexIntermediate'), ('rightHand', 'rightIndexIntermediate'))

AVATAR_SCRIPT = """(async () => {
  const data = %s, id = %s, sourceSha = %s, names = %s, pre = %d, post = %d;
  const stage = window.__avatarStage, THREE = window.__avatarThree;
  if (!(await stage.loadMotion(data, id, () => true, sourceSha))) throw new Error('loadMotion refused');
  stage.pause();
  const canvas = stage.renderer.domElement, W = canvas.width, H = canvas.height;
  const frames = Math.round(stage.clock.duration * 30), joints = [], images = [];
  const shot = () => stage.renderer.domElement.toDataURL('image/jpeg', %s).split(',')[1];
  const grab = () => { const row = {};
    for (const name of names) {
      const p = stage.rig.bones[name].getWorldPosition(new THREE.Vector3()).project(stage.camera);
      row[name] = [(p.x + 1) / 2 * W, (1 - p.y) / 2 * H]; }
    return row; };
  const diagnostics = stage.tracks ? stage.tracks.diagnostics : null;
  stage.seek(0); for (let i = 0; i < pre; i++) images.push(shot());
  for (let i = 0; i < frames; i++) { stage.seek(i / 30); joints.push(grab()); images.push(shot()); }
  stage.seek((frames - 1) / 30); for (let i = 0; i < post; i++) images.push(shot());
  stage.stop();
  return JSON.stringify({canvas: [W, H], frames, joints, images, diagnostics});
})()"""


def _samples():
    """Frozen list with every identity re-checked against the synced files and local videos."""
    manifest = read(SOURCE / 'manifest.json'); rows = []
    for sample in manifest['samples']:
        index = sample['index']
        motion_path = SOURCE / 'motions' / f'{index:03d}.json'
        assert sha(motion_path) == sample['motion_sha256'], f'motion file changed: {sample["sample_id"]}'
        source = VIDEOS / f"{sample['sample_id']}.mp4"
        assert BOUND / f'{index:03d}.npz' is not None and source.is_file(), sample['sample_id']
        # human_video_sha256 in the frozen manifest is the hash of the derived 512 clip on Windows,
        # not of the raw video; content identity is checked against the bound pose estimates in _human.
        rows.append(dict(index=index, sample_id=sample['sample_id'], signer_id=sample['signer_id'],
                         motion_frames=sample['frames'], motion_fps=sample['fps'],
                         motion=str(motion_path), motion_sha256=sample['motion_sha256'],
                         source_video=str(source), source_video_sha256=sha(source),
                         windows_human_clip_sha256=sample['human_video_sha256']))
    return manifest, rows


def _freeze(output):
    import zipfile
    manifest, rows = _samples()
    with zipfile.ZipFile(POSE_ARCHIVE) as archive:
        members = _pose_members(archive)
        for row in rows:
            start, end = crop_interval(archive.read(members[row['sample_id'] + '.pkl']))
            row.update(crop_start=start, crop_end_exclusive=end, crop_frames=end - start)
    save(output / 'manifest.json', dict(
        protocol='avatar_human_same_content_v1', created_source=str(SOURCE),
        source_manifest_sha256=sha(SOURCE / 'manifest.json'), samples=rows,
        image_protocol='author_pose_start_end_exclusive_512_square_MP4V_original_fps; '
                       'avatar sampled at 30 fps with 0.2 s pre-roll and 1.0 s post-roll',
        alignment=dict(linear='avatar frame i -> human time i/(n-1)*(m-1)',
                       shift=f'best constant integer shift within +-{SHIFT_SEARCH} frames, no scaling',
                       dtw=f'monotone, band +-{DTW_BAND:.0%} of the length around the linear path'),
        script_sha256=sha(__file__), human_review='NOT_RUN'))
    records = read(SOURCE / 'eval/records.json')
    save(output / 'eval/references.json', [
        dict(sample_id=r['sample_id'], ref_sentence_upstream=r['reference'], gt_gloss=r['reference_gloss'],
             windows_avatar_sentence=r['avatar_sentence'], windows_human_sentence=r['human_sentence'])
        for r in records], evaluation=True)
    print(json.dumps(dict(frozen=len(rows), crop_vs_motion=[
        (r['sample_id'], r['motion_frames'], r['crop_frames']) for r in rows]), ensure_ascii=False), flush=True)


def _human(output):
    """Official crop of every human sentence, then the estimator on every frame."""
    import numpy as np
    manifest = read(output / 'manifest.json'); estimator = _estimator()
    save(output / 'estimator.json', dict(providers=_providers(estimator)))
    for row in manifest['samples']:
        target = output / 'human' / f"{row['index']:03d}.npz"
        if target.exists():
            continue
        clip = output / 'human-clips' / f"{row['index']:03d}.mp4"
        info, _ = write_clip(Path(row['source_video']), clip, row['crop_start'], row['crop_end_exclusive'])
        xy, score = [], []
        for index, frame in sorted(_frames(clip, set(range(info['frames']))).items()):
            points, scores = _person(estimator, frame)
            if points is None:
                raise RuntimeError(f'no person in human frame {index} of {row["sample_id"]}')
            xy.append([[round(float(v), 3) for v in points[c]] for c in range(133)])
            score.append([round(float(v), 4) for v in scores])
        np.savez_compressed(target, xy=np.asarray(xy, np.float32), score=np.asarray(score, np.float32),
                            fps=info['fps'], frames=info['frames'])
        row.update(human_clip=str(clip), human_clip_sha256=sha(clip), human_fps=info['fps'], human_frames=info['frames'])
        # Same sentence, same crop: our estimate at the Windows frame numbers must match theirs.
        bound = dict(np.load(BOUND / f"{row['index']:03d}.npz"))
        mine, theirs = [], []
        for k in np.flatnonzero(bound['valid']):
            frame = int(bound['human_indices'][k]) - row['crop_start']
            assert 0 <= frame < info['frames'], (row['sample_id'], frame)
            assert bound['human_score'][k].shape == (133,)
            mine.append(xy[frame]); theirs.append(bound['human_xy'][k])
        mine, theirs = np.asarray(mine, np.float32), np.asarray(theirs, np.float32)
        gap = np.linalg.norm(mine - theirs, axis=2)
        row['content_check'] = dict(
            frames_compared=int(len(mine)),
            body_median_px=round(float(np.median(gap[:, :11])), 3), body_max_px=round(float(gap[:, :11].max()), 3),
            hand_median_px=round(float(np.median(gap[:, 91:])), 3),
            derived_clip_bytes_equal=(sha(clip) == row['windows_human_clip_sha256']))
        print(json.dumps(dict(human=row['sample_id'], frames=info['frames'], **row['content_check'])), flush=True)
    save(output / 'manifest.json', manifest)


async def _avatar(output):
    manifest = read(output / 'manifest.json')
    names = list(JOINTS)
    with tempfile.TemporaryDirectory(prefix='slbridge-same-content-') as directory:
        process = subprocess.Popen(
            [CHROME, '--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + directory,
             '--window-size=800,600', *CHROME_FLAGS, 'about:blank'],
            env={**os.environ, **CHROME_ENV}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            port_file = Path(directory) / 'DevToolsActivePort'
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
                save(output / 'browser.json', dict(renderer=state['renderer'], canvas=state['canvas'],
                                                  avatar_sha256=state['avatar_sha256']))
                missing = json.loads(await browser.value(
                    "JSON.stringify(%s.filter(n => !window.__avatarStage.rig.bones[n]))" % json.dumps(names)))
                if missing:
                    raise RuntimeError(f'rig has no bone named {missing}')
                for row in manifest['samples']:
                    target = output / 'avatar' / f"{row['index']:03d}.npz"
                    if target.exists():
                        continue
                    bundle = read(Path(row['motion']))
                    result = json.loads(await browser.value(AVATAR_SCRIPT % (
                        json.dumps(bundle['motion']), json.dumps(bundle['motion']['clip']['id']),
                        json.dumps(row['motion_sha256']), json.dumps(names), PRE_ROLL, POST_ROLL, JPEG_QUALITY)))
                    import numpy as np
                    clip = output / 'avatar-clips' / f"{row['index']:03d}.mp4"
                    stats = await asyncio.get_running_loop().run_in_executor(
                        None, _write_clip, clip, result['images'])
                    joints = np.asarray([[result['joints'][i][name] for name in names]
                                         for i in range(result['frames'])], np.float32)
                    np.savez_compressed(target, joints=joints, names=np.asarray(names))
                    row.update(avatar_clip=str(clip), avatar_clip_sha256=sha(clip), avatar_fps=SAMPLE_FPS,
                               avatar_motion_frames=result['frames'], avatar_clip_frames=stats['frames'],
                               avatar_blank=stats['blank'])
                    print(json.dumps(dict(avatar=row['sample_id'], motion_frames=result['frames'],
                                          clip_frames=stats['frames'])), flush=True)
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except Exception:
                process.kill()
    save(output / 'manifest.json', manifest)


def _estimate(output):
    """The estimator on the rendered avatar frames, to cross-check the true joints."""
    import numpy as np
    manifest = read(output / 'manifest.json'); estimator = _estimator()
    for row in manifest['samples']:
        target = output / 'avatar-estimated' / f"{row['index']:03d}.npz"
        if target.exists():
            continue
        first, count = PRE_ROLL, row['avatar_motion_frames']
        xy, score = [], []
        for _, frame in sorted(_frames(Path(row['avatar_clip']), set(range(first, first + count))).items()):
            points, scores = _person(estimator, frame)
            if points is None:
                raise RuntimeError(f'no person in avatar frame of {row["sample_id"]}')
            xy.append([[round(float(v), 3) for v in points[c]] for c in range(133)])
            score.append([round(float(v), 4) for v in scores])
        np.savez_compressed(target, xy=np.asarray(xy, np.float32), score=np.asarray(score, np.float32))
        print(json.dumps(dict(estimated=row['sample_id'])), flush=True)


def _body(xy_or_joints, left, right):
    """Shoulder midpoint and shoulder width of every frame."""
    import numpy as np
    l, r = np.asarray(xy_or_joints)[:, left], np.asarray(xy_or_joints)[:, right]
    return (l + r) / 2, np.linalg.norm(l - r, axis=1)


def _human_series(npz):
    """Estimator output (n, 133, 2) -> joint -> (n, 2), centred and in shoulder widths."""
    xy = npz['xy']; centre, width = _body(xy, 5, 6)
    return {name: (np.asarray(xy)[:, c] - centre) / width[:, None] for name, c in JOINTS.items()}


def _avatar_series(npz):
    """True joints (n, bones, 2) -> joint -> (n, 2), centred and in shoulder widths."""
    names = list(npz['names']); joints = npz['joints']
    centre, width = _body(joints, names.index('leftUpperArm'), names.index('rightUpperArm'))
    return {name: (joints[:, names.index(name)] - centre) / width[:, None] for name in JOINTS}


def _dist(a, b):
    import numpy as np
    return np.linalg.norm(np.asarray(a, np.float32) - np.asarray(b, np.float32), axis=-1)


def _linear(avatar, human):
    """Avatar frame i against the human sequence at i/(n-1)*(m-1), linearly interpolated."""
    import numpy as np
    n, m = len(avatar), len(human)
    position = np.arange(n) * (m - 1) / max(1, n - 1)
    low = np.floor(position).astype(int); high = np.minimum(low + 1, m - 1)
    weight = (position - low)[:, None]
    return _dist(avatar, human[low] * (1 - weight) + human[high] * weight)


def _best_shift(avatar, human):
    """Constant integer shift without scaling; at least 80% of the avatar frames must overlap."""
    n, m = len(avatar), len(human); best = None
    for shift in range(-SHIFT_SEARCH, m - n + SHIFT_SEARCH + 1):
        low, high = max(0, -shift), min(n, m - shift)
        if high - low < 0.8 * n:
            continue
        distances = _dist(avatar[low:high], human[low + shift:high + shift])
        if best is None or float(np.median(distances)) < best[0]:
            best = (float(np.median(distances)), shift, distances)
    return best


def _dtw(avatar, human):
    """Mean step distance of a monotone path inside a band around the linear path."""
    import numpy as np
    n, m = len(avatar), len(human)
    step = _dist(np.asarray(avatar)[:, None, :], np.asarray(human)[None, :, :])
    cost = np.full((n + 1, m + 1), np.inf); length = np.zeros((n + 1, m + 1)); cost[0, 0] = 0
    moves = ((-1, 0), (0, -1), (-1, -1)); band = max(5, int(DTW_BAND * m))
    for i in range(1, n + 1):
        middle = (i - 1) * (m - 1) / max(1, n - 1)
        for j in range(max(1, int(middle - band)), min(m, int(middle + band) + 1) + 1):
            pick = int(np.argmin([cost[i - 1, j], cost[i, j - 1], cost[i - 1, j - 1]]))
            cost[i, j] = step[i - 1, j - 1] + cost[i + moves[pick][0], j + moves[pick][1]]
            length[i, j] = 1 + length[i + moves[pick][0], j + moves[pick][1]]
    return float(cost[n, m] / length[n, m]) if np.isfinite(cost[n, m]) else None


def _spread(values):
    """Median, P90 and maximum over per-frame distances."""
    import numpy as np
    if len(values) == 0:
        return None
    values = np.asarray(values, np.float32)
    return dict(n=int(values.size), median=round(float(np.median(values)), 4),
                p90=round(float(np.percentile(values, 90)), 4), max=round(float(values.max()), 4))


def _compare_sample(avatar, human):
    """Distances in shoulder widths for one sentence; avatar and human are joint -> (n, 2)."""
    out = dict(linear={}, shift={}, shift_error={}, cross={}, dtw={}, hand={})
    for name in WRISTS + ELBOWS:
        cost, shift, distances = _best_shift(avatar[name], human[name])
        out['linear'][name] = _spread(_linear(avatar[name], human[name]))
        out['shift'][name] = shift; out['shift_error'][name] = _spread(distances)
    for side, other in (('leftHand', 'rightHand'), ('rightHand', 'leftHand')):
        finger = side.replace('Hand', 'IndexIntermediate')
        out['cross'][side] = _spread(_best_shift(avatar[side], human[other])[2])
        out['dtw'][side] = _dtw(avatar[side], human[side])
        shift = out['shift'][side]; n, m = len(avatar[side]), len(human[side])
        low, high = max(0, -shift), min(n, m - shift)
        out['hand'][side] = _spread(_dist(avatar[side][low:high] - avatar[finger][low:high],
                                          human[side][low + shift:high + shift] - human[finger][low + shift:high + shift]))
    out['amplitude'] = {name: dict(avatar=float(np.median(_dist(avatar[name], avatar[name].mean(axis=0)))),
                                   human=float(np.median(_dist(human[name], human[name].mean(axis=0)))))
                        for name in WRISTS}
    out['speed'] = {name: dict(avatar=float(np.median(_dist(avatar[name][1:], avatar[name][:-1]))),
                               human=float(np.median(_dist(human[name][1:], human[name][:-1]))))
                    for name in WRISTS}
    return out


def _mean_of(result, group, names):
    values = [result[group][name]['median'] for name in names if result[group].get(name)]
    return sum(values) / len(values) if values else None


def _compare(output):
    import numpy as np
    manifest = read(output / 'manifest.json'); rows = []
    for sample in manifest['samples']:
        index = sample['index']
        human = _human_series(dict(np.load(output / 'human' / f'{index:03d}.npz')))
        truth = _avatar_series(dict(np.load(output / 'avatar' / f'{index:03d}.npz')))
        estimated_path = output / 'avatar-estimated' / f'{index:03d}.npz'
        estimated = _human_series(dict(np.load(estimated_path))) if estimated_path.exists() else None
        row = dict(index=index, sample_id=sample['sample_id'], signer_id=sample['signer_id'],
                   motion_frames=sample['motion_frames'], crop_frames=sample['crop_frames'],
                   length_ratio=round(sample['motion_frames'] / sample['crop_frames'], 3),
                   true=_compare_sample(truth, human))
        if estimated is not None:
            row['estimated'] = _compare_sample(estimated, human)
        rows.append(row)
        print(json.dumps(dict(compared=sample['sample_id'])), flush=True)

    def across(group, names):
        return dict(linear=_stats([_mean_of(r['true'], 'linear', names) for r in rows]),
                    best_shift=_stats([_mean_of(r['true'], 'shift_error', names) for r in rows]),
                    dtw=_stats([sum(r['true']['dtw'][n] for n in names) / len(names) for r in rows
                                if all(r['true']['dtw'][n] is not None for n in names)]),
                    per_sample_best_shift=[_mean_of(r['true'], 'shift_error', names) for r in rows],
                    best_shift_frames={name: [r['true']['shift'][name] for r in rows] for name in names})

    amplitude = [r['true']['amplitude'][n]['avatar'] / r['true']['amplitude'][n]['human'] for r in rows for n in WRISTS]
    speed = [r['true']['speed'][n]['avatar'] / r['true']['speed'][n]['human'] for r in rows for n in WRISTS]
    summary = dict(
        protocol='avatar_human_same_content_v1', n=len(rows),
        caveat='geometric comparison in keypoint space; neither performance is judged as sign language',
        wrist=across('wrist', WRISTS), elbow=dict(
            best_shift=_stats([_mean_of(r['true'], 'shift_error', ELBOWS) for r in rows]),
            best_shift_frames={name: [r['true']['shift'][name] for r in rows] for name in ELBOWS}),
        wrist_opposite_side=_stats([r['true']['cross'][n]['median'] for r in rows for n in WRISTS]),
        hand_vector_at_best_shift=_stats([r['true']['hand'][n]['median'] for r in rows for n in WRISTS]),
        amplitude_ratio_avatar_over_human=_stats(amplitude), speed_ratio_avatar_over_human=_stats(speed),
        length_ratio=_stats([r['length_ratio'] for r in rows]), rows=rows)
    if all('estimated' in r for r in rows):
        summary['wrist_from_estimator'] = dict(
            best_shift=_stats([_mean_of(r['estimated'], 'shift_error', WRISTS) for r in rows]),
            true_best_shift=_stats([_mean_of(r['true'], 'shift_error', WRISTS) for r in rows]))
    save(output / 'eval/records.json', rows, evaluation=True)
    save(output / 'eval/summary.json', summary, evaluation=True)
    print(json.dumps({k: v for k, v in summary.items()
                      if k not in ('rows', 'wrist', 'elbow')}, ensure_ascii=False), flush=True)
    print(json.dumps(dict(wrist={k: v for k, v in summary['wrist'].items() if k != 'per_sample_best_shift'}), ensure_ascii=False), flush=True)


def _stats(values):
    """Median, P90 and range over per-sentence numbers."""
    import numpy as np
    values = [v for v in values if v is not None]
    if not values:
        return None
    return dict(n=len(values), median=round(float(np.median(values)), 4),
                p90=round(float(np.percentile(values, 90)), 4), min=round(float(min(values)), 4),
                max=round(float(max(values)), 4))


SOURCE_SCRIPT = """(async () => {
  const data = %s, id = %s, sourceSha = %s;
  const stage = window.__avatarStage;
  if (!(await stage.loadMotion(data, id, () => true, sourceSha))) throw new Error('loadMotion refused');
  const poses = stage.clip.poses;
  const positions = [];
  for (let i = 0; i < poses.length; i++)
    positions.push(stage.tracks.mapper.sourcePositions(poses[i]).map(v => [v.x, v.y, v.z]));
  stage.stop();
  return JSON.stringify({positions, rest: data.restJoints});
})()"""


async def _source(output):
    """World positions of the native motion's own skeleton, before any retargeting."""
    import numpy as np
    manifest = read(output / 'manifest.json')
    with tempfile.TemporaryDirectory(prefix='slbridge-source-joints-') as directory:
        process = subprocess.Popen(
            [CHROME, '--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + directory,
             '--window-size=800,600', *CHROME_FLAGS, 'about:blank'],
            env={**os.environ, **CHROME_ENV}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            port_file = Path(directory) / 'DevToolsActivePort'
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
                await browser.value(INIT_SCRIPT)
                for row in manifest['samples']:
                    target = output / 'avatar-source' / f"{row['index']:03d}.npz"
                    if target.exists():
                        continue
                    bundle = read(Path(row['motion']))
                    result = json.loads(await browser.value(SOURCE_SCRIPT % (
                        json.dumps(bundle['motion']), json.dumps(bundle['motion']['clip']['id']),
                        json.dumps(row['motion_sha256']))))
                    target.parent.mkdir(parents=True, exist_ok=True)
                    np.savez_compressed(target, positions=np.asarray(result['positions'], np.float32),
                                        rest=np.asarray(result['rest'], np.float32))
                    print(json.dumps(dict(source=row['sample_id'], frames=len(result['positions']))), flush=True)
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except Exception:
                process.kill()


def _source_series(npz):
    """Native skeleton in shoulder-width units, centred on its own shoulder midpoint."""
    positions = npz['positions']
    left, right = positions[:, 16], positions[:, 17]
    centre = (left + right) / 2; width = np.linalg.norm(left - right, axis=1)
    return {name: (positions[:, joint] - centre) / width[:, None] for name, joint in SOURCE_JOINTS.items()}


def _affine_residual(source, target):
    """Best constant shift and orthographic map fitted on shoulders and elbows; wrist residual."""
    names = list(WRISTS + ELBOWS); best = None
    n, m = len(source['leftHand']), len(target['leftHand'])
    for shift in range(-SHIFT_SEARCH, m - n + SHIFT_SEARCH + 1):
        low, high = max(0, -shift), min(n, m - shift)
        if high - low < 0.8 * n:
            continue
        design = np.concatenate([np.concatenate([source[name][low:high], np.ones((high - low, 1), np.float32)], axis=1)
                                 for name in names])
        response = np.concatenate([target[name][low + shift:high + shift] for name in names])
        matrix, *_ = np.linalg.lstsq(design, response, rcond=None)
        residual = np.concatenate([
            _dist(np.concatenate([source[name][low:high], np.ones((high - low, 1), np.float32)], axis=1) @ matrix,
                  target[name][low + shift:high + shift]) for name in WRISTS])
        if best is None or float(np.median(residual)) < best[0]:
            best = (float(np.median(residual)), shift, residual)
    return best


def _limb(series, shoulder, elbow, wrist):
    """Upper-arm and forearm length in shoulder widths: 3D for the source, least-foreshortened frames in 2D."""
    upper = np.percentile(_dist(series[shoulder], series[elbow]), 95)
    fore = np.percentile(_dist(series[elbow], series[wrist]), 95)
    return (float(upper), float(fore))


def _decompose(output):
    """Where the wrist deviation arises: native motion against the video, or retargeting against the motion."""
    manifest = read(output / 'manifest.json'); rows = []
    for sample in manifest['samples']:
        index = sample['index']
        human = _human_series(dict(np.load(output / 'human' / f'{index:03d}.npz')))
        avatar = _avatar_series(dict(np.load(output / 'avatar' / f'{index:03d}.npz')))
        source = _source_series(dict(np.load(output / 'avatar-source' / f'{index:03d}.npz')))
        to_human = _affine_residual(source, human); to_avatar = _affine_residual(source, avatar)
        rows.append(dict(
            index=index, sample_id=sample['sample_id'],
            source_to_human=dict(wrist_median=to_human[0], shift=to_human[1]),
            source_to_avatar=dict(wrist_median=to_avatar[0], shift=to_avatar[1]),
            limb=dict(
                human=dict(left=_limb(human, 'leftUpperArm', 'leftLowerArm', 'leftHand'),
                           right=_limb(human, 'rightUpperArm', 'rightLowerArm', 'rightHand')),
                avatar=dict(left=_limb(avatar, 'leftUpperArm', 'leftLowerArm', 'leftHand'),
                            right=_limb(avatar, 'rightUpperArm', 'rightLowerArm', 'rightHand')),
                source=dict(left=_limb(source, 'leftUpperArm', 'leftLowerArm', 'leftHand'),
                            right=_limb(source, 'rightUpperArm', 'rightLowerArm', 'rightHand')))))
        print(json.dumps(dict(decomposed=sample['sample_id'], source_to_human=round(to_human[0], 4),
                              source_to_avatar=round(to_avatar[0], 4))), flush=True)

    def limb_side(kind, side, part):
        return [r['limb'][kind][side][part] for r in rows]
    summary = dict(
        protocol='avatar_human_deviation_decomposition_v1', n=len(rows),
        caveat='orthographic map fitted per sentence on shoulders and elbows; wrist residual in shoulder widths',
        source_to_human_wrist=_stats([r['source_to_human']['wrist_median'] for r in rows]),
        source_to_avatar_wrist=_stats([r['source_to_avatar']['wrist_median'] for r in rows]),
        source_to_human_shift=[r['source_to_human']['shift'] for r in rows],
        source_to_avatar_shift=[r['source_to_avatar']['shift'] for r in rows],
        limb_length_shoulder_widths={
            kind: {label: _stats(limb_side(kind, side, part) + limb_side(kind, other, part))
                   for label, side, other, part in (('upper_arm', 'left', 'right', 0), ('forearm', 'left', 'right', 1))}
            for kind in ('human', 'avatar', 'source')},
        rows=rows)
    save(output / 'eval/decomposition.json', summary, evaluation=True)
    print(json.dumps({k: v for k, v in summary.items() if k != 'rows'}, ensure_ascii=False), flush=True)


async def _recognize(output, gap):
    """Realtime replay of the avatar and human clips through the configured live endpoint."""
    manifest = read(output / 'manifest.json')
    await _runtime(output, 'runtime.json')
    samples = []
    for sample in manifest['samples']:
        samples.append(dict(sample_id=sample['sample_id'] + '--avatar', case_id=f"{sample['index']:03d}--avatar",
                            kind='avatar', video=sample['avatar_clip'], video_sha256=sample['avatar_clip_sha256'],
                            fps=SAMPLE_FPS, frames=sample['avatar_clip_frames']))
        samples.append(dict(sample_id=sample['sample_id'] + '--human', case_id=f"{sample['index']:03d}--human",
                            kind='human', video=sample['human_clip'], video_sha256=sample['human_clip_sha256'],
                            fps=sample['human_fps'], frames=sample['human_frames']))
    for index, sample in enumerate(samples):
        target = output / 'outputs-live' / f"{sample['case_id']}.json"
        if target.exists() and read(target)['request_status'] == 'ok':
            continue
        assert sha(Path(sample['video'])) == sample['video_sha256']
        # A failed session (e.g. a transient overload) is retried a bounded number of times; every
        # failed attempt is logged and kept beside the results.
        attempts_log = output / 'recognize-retries.json'
        retries = read(attempts_log) if attempts_log.exists() else []
        live = None
        for attempt in range(1, 4):
            await asyncio.sleep(gap if attempt == 1 else 3.0)
            # The avatar clips already end with 1.0 s of stillness (as in the frozen run) and are not
            # padded further; padding them again made the end-of-sentence translation overflow the
            # 16-frame input queue.  Human clips keep the usual 1.2 s repeated tail.
            tail = 1.2 if sample['kind'] == 'human' else 0.0
            live = await one(sample, LIVE_WS, index + 1, tail)
            if live['request_status'] == 'ok' and target.exists():
                break
            if target.exists():
                failed = output / 'outputs-live-failed' / target.name
                serial = 1
                while failed.exists():
                    serial += 1
                    failed = failed.with_name(f'{target.stem}.{serial}{target.name[len(target.suffix):]}')
                failed.parent.mkdir(exist_ok=True); target.replace(failed)
            save(target, live)
            if live['request_status'] == 'ok':
                break
            retries.append(dict(case_id=sample['case_id'], attempt=attempt, error=live.get('error'),
                                sent_frames=live['sent_frames']))
            save(attempts_log, retries)
        print(json.dumps(dict(recognized=sample['case_id'], status=live['request_status'], attempts=attempt,
                              text=live_result(live)['text']), ensure_ascii=False), flush=True)
        if live['request_status'] != 'ok':
            raise SystemExit('A live session kept failing; stopping instead of sending more sessions to the service.')


def _latency(values):
    import numpy as np
    values = [v for v in values if v is not None]
    return dict(n=len(values), p50=round(float(np.median(values)), 1),
                p95=round(float(np.percentile(values, 95)), 1)) if values else None


def _score(output):
    from experiments.p1.eval import metrics
    manifest = read(output / 'manifest.json')
    refs = {r['sample_id']: r for r in read(output / 'eval/references.json')}
    rows = []
    for sample in manifest['samples']:
        for kind in ('avatar', 'human'):
            case = f"{sample['index']:03d}--{kind}"
            data = read(output / 'outputs-live' / f'{case}.json'); live = live_result(data)
            ref = dict(refs[sample['sample_id']]); ref.pop('sample_id')
            rows.append(dict(index=sample['index'], sample_id=sample['sample_id'], kind=kind, **ref,
                             gloss=live['predicted_gloss'], sentence=live['text'],
                             gloss_exact=metrics.gloss_tokens(ref['gt_gloss']) == metrics.gloss_tokens(' '.join(live['predicted_gloss'])),
                             sentence_exact=metrics.normalize_text(live['text']) == metrics.normalize_text(ref['ref_sentence_upstream']),
                             windows_sentence_exact=metrics.normalize_text(
                                 ref['windows_avatar_sentence' if kind == 'avatar' else 'windows_human_sentence'])
                             == metrics.normalize_text(ref['ref_sentence_upstream']),
                             request_status=live['request_status'], first_word_ms=live['first_word_ms']))
    summary = dict(n=len(manifest['samples']))
    for kind in ('avatar', 'human'):
        part = [r for r in rows if r['kind'] == kind]
        summary[kind] = dict(
            request_ok=sum(r['request_status'] == 'ok' for r in part),
            gloss_sequence_exact=sum(r['gloss_exact'] for r in part),
            gloss_nonempty=sum(bool(r['gloss']) for r in part),
            sentence_exact=sum(r['sentence_exact'] for r in part),
            sentence_nonempty=sum(bool(r['sentence']) for r in part),
            word_wer=metrics.corpus_wer([(r['gt_gloss'], ' '.join(r['gloss'])) for r in part]),
            windows_sentence_exact=sum(r['windows_sentence_exact'] for r in part),
            first_word_ms=_latency([r['first_word_ms'] for r in part]))
    save(output / 'eval/recognition-records.json', rows, evaluation=True)
    save(output / 'eval/recognition.json', summary, evaluation=True)
    with (output / 'eval/recognition.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['index', 'sample_id', 'kind', 'reference', 'reference_gloss', 'gloss', 'sentence',
                         'gloss_exact', 'sentence_exact', 'windows_sentence', 'windows_sentence_exact'])
        for r in rows:
            writer.writerow([r['index'], r['sample_id'], r['kind'], r['ref_sentence_upstream'], r['gt_gloss'],
                             ' '.join(r['gloss']), r['sentence'], r['gloss_exact'], r['sentence_exact'],
                             r['windows_avatar_sentence' if r['kind'] == 'avatar' else 'windows_human_sentence'],
                             r['windows_sentence_exact']])
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=['freeze', 'human', 'avatar', 'estimate', 'compare', 'source', 'decompose', 'recognize', 'score'])
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/avatar-human-compare-20261124')
    parser.add_argument('--gap', type=float, default=0.5)
    args = parser.parse_args(); output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'artifacts'):
        parser.error('Use an artifact directory')
    for name in ('human', 'human-clips', 'avatar', 'avatar-clips', 'avatar-estimated', 'avatar-source', 'eval', 'outputs-live'):
        (output / name).mkdir(parents=True, exist_ok=True)
    if args.phase == 'freeze':
        _freeze(output)
    elif args.phase == 'human':
        _human(output)
    elif args.phase == 'avatar':
        asyncio.run(_avatar(output))
    elif args.phase == 'estimate':
        _estimate(output)
    elif args.phase == 'compare':
        _compare(output)
    elif args.phase == 'source':
        asyncio.run(_source(output))
    elif args.phase == 'decompose':
        _decompose(output)
    elif args.phase == 'recognize':
        asyncio.run(_recognize(output, args.gap))
    else:
        _score(output)
