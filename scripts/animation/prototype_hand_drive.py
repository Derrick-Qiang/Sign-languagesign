"""Prototype: drive the avatar's hand and finger bones from external 3D joint targets.

The production retarget takes finger rotations verbatim from the fitted motion, and those
fits carry wrong palm facing and handshapes (measured: fingertip configuration deviates
0.59 shoulder widths from the signer while the wrist deviates only 0.07).  This
prototype re-points the hand bone and all 30 finger bones after each production
``seek``, toward 3D joint targets supplied per frame.  Target sources:

* ``source`` -- the motion's own skeleton finger joints (forward kinematics via the
  stage's mapper).  Machinery check only: driven from the same data the stage already
  renders, the per-bone rotation difference to the default render must be small.
* ``hands`` -- per-frame mapped payloads from ``hands-mapped.json``: per frame, per side,
  the wrist anchor in avatar world space, the desired hand world orientation quaternion,
  and 21 hand landmarks expressed in the hand's palm frame.  Built from a dedicated hand
  model (e.g. MediaPipe) read off the signer's video.
* ``off`` -- the untouched production render, for in-browser comparison.

Runs only against a scratch page in a scratch browser: no product code changes, no
weights touched, outputs under artifacts/.
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import numpy as np

ROOT = REPO_ROOT
from scripts.diagnostics.validate_realtime_pipeline import read, save, sha
from scripts.animation.evaluate_avatar_motion_linux import (
    Browser, CHROME, CHROME_ENV, CHROME_FLAGS, BLANK_PAGE_URL, PAGE_HTML, PRODUCT, SAMPLE_FPS, JPEG_QUALITY)

MOTION_DIR = ROOT / 'artifacts/avatar-train-sentences-20261112/motions'
FINGERS = {'Thumb': [1, 2, 3, 4], 'Index': [5, 6, 7, 8], 'Middle': [9, 10, 11, 12],
           'Ring': [13, 14, 15, 16], 'Little': [17, 18, 19, 20]}
BONE_SUFFIX = {'Thumb': ['Metacarpal', 'Proximal', 'Distal']}
for finger in ('Index', 'Middle', 'Ring', 'Little'):
    BONE_SUFFIX[finger] = ['Proximal', 'Intermediate', 'Distal']
# Source-skeleton joints per finger per side (retarget.js `links`).
SOURCE_JOINTS = {'Thumb': ([37, 38, 39], [52, 53, 54]), 'Index': ([25, 26, 27], [40, 41, 42]),
                 'Middle': ([28, 29, 30], [43, 44, 45]), 'Ring': ([34, 35, 36], [49, 50, 51]),
                 'Little': ([31, 32, 33], [46, 47, 48])}

BOOTSTRAP = """(async () => {
  const {MotionStage} = await import('/animation/static/stage.js');
  const THREE = await import('/animation/vendor/three.module.js');
  const stage = new MotionStage(document.getElementById('stage'), () => {});
  await stage.ready;
  window.__avatarStage = stage; window.__avatarThree = THREE;
  window.__setWorld = (bone, quat) => {
    const parent = bone.parent.getWorldQuaternion(new THREE.Quaternion());
    bone.quaternion.copy(parent.invert().multiply(quat));
    bone.updateWorldMatrix(false, true);
  };
  stage.rig.reset(); stage.model.updateMatrixWorld(true);
  const bones = [];
  for (const side of ['left', 'right']) for (const [finger, suffixes] of Object.entries(%s))
    for (const suffix of suffixes) {
      const bone = stage.rig.bones[side + finger + suffix];
      if (!bone) throw new Error('missing bone ' + side + finger + suffix);
      const child = bone.children.find(c => c.isBone);
      const from = child ? child.getWorldPosition(new THREE.Vector3())
                         : bone.parent.getWorldPosition(new THREE.Vector3());
      const dir = bone.getWorldPosition(new THREE.Vector3()).sub(from).normalize();
      bones.push({bone, name: side + finger + suffix, restDir: dir,
                  restWorld: bone.getWorldQuaternion(new THREE.Quaternion())});
    }
  const byName = {}; for (const r of bones) byName[r.name] = r;
  const hand = {};
  for (const side of ['left', 'right']) {
    const bone = stage.rig.bones[side + 'Hand'];
    const w = bone.getWorldPosition(new THREE.Vector3());
    const toLocal = bone.getWorldQuaternion(new THREE.Quaternion()).invert();
    const index = stage.rig.bones[side + 'IndexProximal'].getWorldPosition(new THREE.Vector3()).sub(w).applyQuaternion(toLocal);
    const little = stage.rig.bones[side + 'LittleProximal'].getWorldPosition(new THREE.Vector3()).sub(w).applyQuaternion(toLocal);
    const xw = index.clone().normalize(), yw = little.clone().normalize();
    const zw = new THREE.Vector3().crossVectors(xw, yw).normalize();
    hand[side] = {bone, restWorld: bone.getWorldQuaternion(new THREE.Quaternion()),
      palm_x: xw, palm_y: yw, hand_len:
      stage.rig.bones[side + 'MiddleProximal'].getWorldPosition(new THREE.Vector3()).sub(w).length(),
      rest_palm_world: [xw.x, xw.y, xw.z, yw.x, yw.y, yw.z, zw.x, zw.y, zw.z],
      rest_world_quat: (() => { const q = bone.getWorldQuaternion(new THREE.Quaternion());
        return [q.x, q.y, q.z, q.w]; })()};
  }
  window.__drive = {bones, byName, hand};
  const stage_ = stage;
  window.__driveSourceFrame = index => {
    const pose = stage_.clip.poses[Math.min(index, stage_.clip.poses.length - 1)];
    const positions = stage_.tracks.mapper.sourcePositions(pose);
    for (const side of ['left', 'right']) {
      const pick = side === 'left' ? 0 : 1;
      for (const [finger, [lj, rj]] of Object.entries(%s)) {
        const joints = side === 'left' ? lj : rj;
        const suffixes = %s[finger];
        for (let b = 0; b < 3; b++) {
          const record = window.__drive.byName[side + finger + suffixes[b]];
          const from = positions[joints[b]], to = positions[joints[Math.min(b + 1, 2)]];
          const dir = new THREE.Vector3(to[0] - from[0], to[1] - from[1], to[2] - from[2]);
          if (!Number.isFinite(dir.x) || dir.lengthSq() < 1e-8) continue;
          dir.normalize();
          const q = new THREE.Quaternion().setFromUnitVectors(record.restDir, dir).multiply(record.restWorld);
          window.__setWorld(record.bone, q);
        }
      }
    }
  };
  window.__driveMapped = payload => {
    if (!payload) return;
    for (const side of ['left', 'right']) {
      const frame = payload[side];
      if (!frame) continue;
      if (frame.hand_quat) window.__setWorld(window.__drive.hand[side].bone,
        new THREE.Quaternion(...frame.hand_quat).multiply(window.__drive.hand[side].restWorld));
      for (const [name, dir] of Object.entries(frame.bones || {})) {
        const record = window.__drive.byName[name];
        if (!record) throw new Error('no record ' + name);
        const want = new THREE.Vector3(...dir).normalize();
        if (!Number.isFinite(want.x) || want.lengthSq() < 1e-8) continue;
        window.__setWorld(record.bone,
          new THREE.Quaternion().setFromUnitVectors(record.restDir, want).multiply(record.restWorld));
      }
    }
  };
  // Per-bone angle between the current pose and a captured baseline (driven vs default).
  window.__diffState = {values: []};
  window.__captureQuats = () => {
    const out = {};
    for (const record of window.__drive.bones) {
      const q = record.bone.getWorldQuaternion(new THREE.Quaternion());
      out[record.name] = [q.x, q.y, q.z, q.w];
    }
    return out;
  };
  window.__diffSummary = baseline => {
    for (const record of window.__drive.bones) {
      const q = record.bone.getWorldQuaternion(new THREE.Quaternion());
      const b = new THREE.Quaternion(...baseline[record.name]);
      window.__diffState.values.push(THREE.MathUtils.radToDeg(q.angleTo(b)));
    }
    const all = window.__diffState.values.slice().sort((a, b) => a - b);
    return JSON.stringify({samples: all.length, median: all[Math.floor(all.length / 2)],
                           p90: all[Math.floor(all.length * 0.9)], max: all[all.length - 1]});
  };
  const canvas = stage.renderer.domElement;
  const gl = stage.renderer.getContext();
  const ext = gl.getExtension('WEBGL_debug_renderer_info');
  return JSON.stringify({renderer: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
    canvas: [canvas.width, canvas.height], avatar_sha256: stage.presentation?.avatar_sha256 || null,
    profile: stage.profile, finger_bones: bones.length, context_lost: gl.isContextLost()});
})()"""

RENDER_SCRIPT = """(async init => {
  const {bundle, id, sourceSha, drive, payload, withDefault, fps, quality} = init;
  const stage = window.__avatarStage;
  if (!(await stage.loadMotion(bundle, id, () => true, sourceSha))) throw new Error('loadMotion refused');
  stage.pause();
  const canvas = stage.renderer.domElement;
  const shoot = () => canvas.toDataURL('image/jpeg', quality).split(',')[1];
  const frames = Math.round(stage.clock.duration * fps);
  const driven = []; let default_images = null; let default_summary = null; let driven_summary = null;
  for (let i = 0; i < frames; i++) {
    stage.seek(i / fps);
    if (drive === 'off') { driven.push(shoot()); continue; }
    const baseline = window.__captureQuats();
    if (drive === 'source') window.__driveSourceFrame(i);
    else if (drive === 'hands' && payload) window.__driveMapped(payload && payload[i]);
    driven_summary = window.__diffSummary(baseline);
    driven.push(shoot());
  }
  if (withDefault) {
    default_images = [];
    for (let i = 0; i < frames; i++) { stage.seek(i / fps); default_images.push(shoot()); }
    default_summary = {skipped: 'default pass has no drive diff'};
  }
  stage.stop();
  return JSON.stringify({frames, driven, default_images, driven_summary, default_summary,
    context_lost: stage.renderer.getContext().isContextLost()});
})"""


async def palm_frame(output):
    """Dump the avatar's rest palm basis (world axes) per side, for the mapping phase."""
    with tempfile.TemporaryDirectory(prefix='slbridge-palm-') as directory:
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
                    "(() => { document.open(); document.write(%s); document.close(); return 'ok'; })()"
                    % json.dumps(PAGE_HTML))
                await browser.value(BOOTSTRAP % (
                    json.dumps(BONE_SUFFIX), json.dumps(SOURCE_JOINTS), json.dumps(BONE_SUFFIX)))
                state = json.loads(await browser.value(
                    "JSON.stringify({left: {rest_palm_world: window.__drive.hand.left.rest_palm_world,"
                    " rest_world_quat: window.__drive.hand.left.rest_world_quat},"
                    " right: {rest_palm_world: window.__drive.hand.right.rest_palm_world,"
                    " rest_world_quat: window.__drive.hand.right.rest_world_quat},"
                    " left_len: window.__drive.hand.left.hand_len, right_len: window.__drive.hand.right.hand_len,"
                    " avatar_sha256: window.__avatarStage.presentation?.avatar_sha256 || null})"))
                save(output / 'palm-frame.json', state)
                print(json.dumps(state), flush=True)
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except Exception:
                process.kill()


async def render(output, drive, limit, source_compare):
    """Render the 30 same-content motions with the chosen driver; optional default twin."""
    import httpx
    if (output / 'manifest.json').exists():
        raise ValueError('Use a new output directory')
    bundles = sorted(MOTION_DIR.glob('*.json'))
    if not bundles:
        raise SystemExit(f'no motion bundles under {MOTION_DIR}')
    if limit:
        bundles = bundles[:limit]
    mapped = None
    if drive == 'hands':
        path = output / 'hands-mapped.json'
        if not path.exists():
            raise SystemExit('hands drive needs hands-mapped.json (produced once the hand-model extraction exists)')
        mapped = read(path)
    (output / 'clips').mkdir(parents=True, exist_ok=True); (output / 'render').mkdir(parents=True, exist_ok=True)
    (output / 'thumbnails').mkdir(parents=True, exist_ok=True)
    loop = asyncio.get_running_loop()
    with tempfile.TemporaryDirectory(prefix='slbridge-hand-drive-') as directory:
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
                    "(() => { document.open(); document.write(%s); document.close(); return 'ok'; })()"
                    % json.dumps(PAGE_HTML))
                state = json.loads(await browser.value(BOOTSTRAP % (
                    json.dumps(BONE_SUFFIX), json.dumps(SOURCE_JOINTS), json.dumps(BONE_SUFFIX))))
                if state['context_lost'] or 'NVIDIA' not in str(state['renderer']) or state['finger_bones'] != 30:
                    raise RuntimeError(f'bootstrap failed: {state}')
                save(output / 'browser.json', dict(renderer=state['renderer'], canvas=state['canvas'],
                                                  avatar_sha256=state['avatar_sha256'], drive=drive,
                                                  finger_bones=state['finger_bones'],
                                                  source_compare=source_compare))
                for position, bundle_path in enumerate(bundles):
                    bundle_doc = read(bundle_path)
                    motion = bundle_doc['motion']; clip_id = motion['clip']['id']
                    index = int(bundle_path.stem)
                    payload = mapped.get(clip_id) if mapped else None
                    if drive == 'hands' and payload is None:
                        raise SystemExit(f'hands-mapped.json has no entry for {clip_id}')
                    for variant in (['driven', 'default'] if source_compare else ['driven']):
                        clip = output / 'clips' / f'{index:03d}--{variant}.mp4'
                        sidecar = output / 'render' / f'{index:03d}--{variant}.json'
                        if sidecar.exists() and clip.exists():
                            continue
                        started = time.perf_counter()
                        init = dict(bundle=motion, id=clip_id, sourceSha=motion['sha256'], drive=drive,
                                    payload=payload['frames'] if drive == 'hands' and payload else None,
                                    withDefault=bool(source_compare and variant == 'driven'),
                                    fps=SAMPLE_FPS, quality=JPEG_QUALITY)
                        result = json.loads(await browser.value(RENDER_SCRIPT + '(' + json.dumps(init) + ')'))
                        if result['context_lost']:
                            raise RuntimeError('WebGL context lost')
                        stats = await loop.run_in_executor(None, _write_clip, clip, result['driven'])
                        info = dict(index=index, clip_id=clip_id, variant=variant, drive=drive,
                                    planned_frames=round(motion['clip']['frames'] / motion['clip']['fps'] * SAMPLE_FPS),
                                    wall_ms=round((time.perf_counter() - started) * 1000, 1),
                                    driven_angles=result['driven_summary'],
                                    source_sha256=sha(bundle_path), **stats)
                        if result['default_images']:
                            stats = await loop.run_in_executor(None, _write_clip, clip, result['default_images'])
                            info['default_frames'] = stats['frames']
                            info['default_angles'] = result['default_summary']
                        save(sidecar, info)
                        if result['default_images']:
                            strip = await loop.run_in_executor(None, _strip, clip, result['driven'], result['default_images'])
                            strip_path = output / 'thumbnails' / f'{index:03d}.jpg'
                            await loop.run_in_executor(None, _write_image, strip_path, strip)
                        print(json.dumps(dict(rendered=clip_id, variant=variant, of=len(bundles),
                                              frames=stats['frames'],
                                              driven_angles=info['driven_angles'])), flush=True)
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except Exception:
                process.kill()


def _strip(path, driven, default):
    """Side-by-side middle frames: driven left, default right, for a visual check."""
    import cv2
    pick = len(driven) // 2
    tiles = []
    for encoded in (driven[pick], default[pick]):
        image = cv2.imdecode(np.frombuffer(base64.b64decode(encoded), np.uint8), cv2.IMREAD_COLOR)
        tiles.append(cv2.resize(image, (256, 256)))
    return cv2.hconcat(tiles)


def _samples(output):
    """The 30 same-content motions; identity re-checked against the synced bundle files."""
    manifest = read(ROOT / 'artifacts/avatar-human-compare-20261124/manifest.json')
    rows = []
    for sample in manifest['samples']:
        bundle = MOTION_DIR / f"{sample['index']:03d}.json"
        assert sha(bundle) == sample['motion_sha256'], sample['sample_id']
        rows.append(dict(index=sample['index'], sample_id=sample['sample_id'],
                         motion_frames=sample['motion_frames']))
    return rows


def _estimate_driven(output):
    """RTMPose on the driven clips; what the recogniser would actually receive."""
    from scripts.animation.diagnose_avatar_pose_estimation import _estimator, _frames, _person
    estimator = _estimator()
    for sample in _samples(output):
        index = sample['index']
        target = output / 'estimated' / f'{index:03d}.npz'
        if target.exists():
            continue
        clip = output / 'clips' / f'{index:03d}--driven.mp4'
        target.parent.mkdir(parents=True, exist_ok=True)
        frames = sample['motion_frames']
        xy = []; score = []
        for _, frame in sorted(_frames(clip, set(range(frames))).items()):
            points, scores = _person(estimator, frame)
            if points is None:
                raise RuntimeError(f'no person in driven frame of {sample["sample_id"]}')
            xy.append([[round(float(v), 3) for v in points[c]] for c in range(133)])
            score.append([round(float(v), 4) for v in scores])
        np.savez_compressed(target, xy=np.asarray(xy, np.float32), score=np.asarray(score, np.float32))
        print(json.dumps(dict(estimated=sample['sample_id'])), flush=True)


def _verify(output, device):
    """Openness of the driven hands, plus direct-inference recognition against baselines."""
    from experiments.p1.eval import metrics
    from scripts.animation.decompose_avatar_recognition import A, H, _part, _window, BUNDLE
    from slbridge.uni_sign import TorchUniSignRuntime, UniSignConfig
    from slbridge.uni_sign_preprocess import prepare_pose_window
    tips = [4, 8, 12, 16, 20]; mcps = [2, 5, 9, 13, 17]

    def openness(xy, base):
        tip_idx = [base + t for t in tips]; mcp_idx = [base + m for m in mcps]
        wrist = xy[:, base]
        palm = np.linalg.norm(xy[:, mcp_idx] - wrist[:, None], axis=2).mean(axis=1)
        return float(np.median(np.linalg.norm(xy[:, tip_idx] - wrist[:, None], axis=2).mean(axis=1)
                               / np.maximum(palm, 1e-6)))

    refs = {r['sample_id']: r for r in read(ROOT / 'artifacts/avatar-human-compare-20261124/eval/references.json')}
    samples = _samples(output)
    config = UniSignConfig.from_bundle(BUNDLE)
    runtime = TorchUniSignRuntime(config, device=device, dtype='bfloat16' if device == 'cuda' else 'float32')
    runtime.load()
    hand_rows = []; rec_rows = []
    for sample in samples:
        index = sample['index']
        driven = dict(np.load(output / 'estimated' / f'{index:03d}.npz', allow_pickle=False))
        human = dict(np.load(ROOT / 'artifacts/avatar-human-compare-20261124/human' / f'{index:03d}.npz', allow_pickle=False))
        count = sample['motion_frames']
        windows = {A: prepare_pose_window(driven['xy'][:count] / 512.0, driven['score'][:count], max_frames=256),
                   H: prepare_pose_window(human['xy'][:count] / 512.0, human['score'][:count], max_frames=256)}
        target = metrics.normalize_text(refs[sample['sample_id']]['ref_sentence_upstream'])
        row = dict(index=index, sample_id=sample['sample_id'], outputs={})
        variants = {'all_avatar': windows[A],
                    'hands_swapped': _window({'body': _part(windows[H], 'body'),
                                              'left': _part(windows[A], 'left'),
                                              'right': _part(windows[A], 'right'),
                                              'face': _part(windows[H], 'face')}, windows[H])}
        for name, window in variants.items():
            text, _ = runtime.infer(window, num_beams=4, max_new_tokens=100)
            text = text.strip()
            row['outputs'][name] = dict(text=text, exact=metrics.normalize_text(text) == target)
        rec_rows.append(row)
        for base in (91, 112):
            hand_rows.append(dict(side='left' if base == 91 else 'right', sample_id=sample['sample_id'],
                                  open_avatar=openness(driven['xy'], base),
                                  open_human=openness(human['xy'], base)))
        print(json.dumps(dict(verified=sample['sample_id'])), flush=True)

    def st(values):
        values = np.asarray([v for _, v in values], np.float32)
        return dict(n=int(values.size), median=round(float(np.median(values)), 4),
                    p90=round(float(np.percentile(values, 90)), 4))
    names = list(rec_rows[0]['outputs'])
    summary = dict(
        protocol='hand_drive_verification_v1', n=len(rec_rows), device=device,
        openness=dict(avatar=st([(r['sample_id'], r['open_avatar']) for r in hand_rows]),
                      human=st([(r['sample_id'], r['open_human']) for r in hand_rows])),
        recognition={name: dict(sentence_exact=sum(int(r['outputs'][name]['exact']) for r in rec_rows),
                                nonempty=sum(bool(r['outputs'][name]['text']) for r in rec_rows))
                     for name in names},
        baselines=dict(all_avatar=3, hands_swapped=7, handshape_deviation_shoulder_widths=0.587,
                       palm_agreement=0.694),
        records=rec_rows)
    save(output / 'eval/verification.json', summary, evaluation=True)
    print(json.dumps({k: v for k, v in summary.items() if k != 'records'}, ensure_ascii=False), flush=True)


def _write_image(path, image):
    import cv2
    if not cv2.imwrite(str(path), image, [cv2.IMWRITE_JPEG_QUALITY, 88]):
        raise RuntimeError(f'could not write {path}')


def _write_clip(path, frames):
    import cv2
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'mp4v'), SAMPLE_FPS, (512, 512))
    if not writer.isOpened():
        raise RuntimeError('MP4V writer unavailable')
    means = []
    for encoded in frames:
        image = cv2.imdecode(np.frombuffer(base64.b64decode(encoded), np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError('frame did not decode')
        if image.shape[:2] != (512, 512):
            image = cv2.resize(image, (512, 512), interpolation=cv2.INTER_AREA)
        writer.write(image); means.append(float(image.mean()))
    writer.release()
    return dict(frames=len(frames), mean_luma_min=round(min(means), 2), mean_luma_max=round(max(means), 2),
                blank=bool(max(means) < 4))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=['render', 'palm', 'estimate', 'verify'])
    parser.add_argument('--drive', choices=['source', 'hands', 'off'], default='source')
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/hand-drive-prototype')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--device', default='cuda')
    parser.add_argument('--source-compare', action='store_true',
                        help='render an untouched default clip of the same motion as well')
    args = parser.parse_args(); output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'artifacts'):
        parser.error('Use an artifact directory')
    output.mkdir(parents=True, exist_ok=True)
    if args.phase == 'render':
        asyncio.run(render(output, args.drive, args.limit, args.source_compare))
    elif args.phase == 'palm':
        asyncio.run(palm_frame(output))
    elif args.phase == 'estimate':
        _estimate_driven(output)
    else:
        _verify(output, args.device)
