"""Avatar motion on the current Linux deployment: render the archive, then re-recognise.

Every motion of the action archive is rendered by the production ``MotionStage``
with the v14A avatar on the real GPU and sampled frame by frame at 30 FPS
(``seek`` then JPEG), so sampling does not depend on render speed.  Each clip is
written as a 512 square MP4V file and sent through the same upload and paced
realtime paths as the human clips.

The archive sentences are not part of CSL-Daily or CE-CSL, so the deployed
CSL-Daily recogniser meets them out of domain and no reference gloss exists.
Re-recognition is therefore reported descriptively; it is not a measure of
whether the avatar signs correctly.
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
from collections import Counter
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = REPO_ROOT
from scripts.diagnostics.validate_realtime_pipeline import one, read, save, sha
from scripts.evaluate_train_accuracy_linux import PRODUCT, LIVE_WS, TAIL_SECONDS, _p, _runtime, _upload
from scripts.validate_training_application import live_result

CHROME = '/usr/bin/google-chrome'
CHROME_ENV = {'__NV_PRIME_RENDER_OFFLOAD': '1', '__GLX_VENDOR_LIBRARY_NAME': 'nvidia'}
CHROME_FLAGS = ['--headless=new', '--no-sandbox', '--disable-dev-shm-usage', '--no-proxy-server',
                '--use-gl=angle', '--use-angle=vulkan', '--enable-features=Vulkan', '--ignore-gpu-blocklist']
SAMPLE_FPS = 30
JPEG_QUALITY = 0.92
LIVE_ATTEMPTS, RETRY_PAUSE = 3, 2.0
PRODUCT_UPLOAD_LIMIT_SECONDS = 15
# A script-free same-origin resource is opened first and its document replaced, so
# the stage imports resolve against the product origin without touching product pages.
BLANK_PAGE_URL = PRODUCT + '/communicate/realtime.css'
PAGE_HTML = ('<!doctype html><html><head><meta charset="utf-8"><title>avatar eval</title></head>'
             '<body style="margin:0;background:#000"><div id="stage" style="width:512px;height:512px"></div>'
             '</body></html>')

INIT_SCRIPT = """(async () => {
  const {MotionStage} = await import('/animation/static/stage.js');
  const THREE = await import('/animation/vendor/three.module.js');
  const stage = new MotionStage(document.getElementById('stage'), () => {});
  await stage.ready;
  window.__avatarStage = stage; window.__avatarThree = THREE;
  const gl = stage.renderer.getContext();
  const ext = gl.getExtension('WEBGL_debug_renderer_info');
  const canvas = stage.renderer.domElement;
  return JSON.stringify({renderer: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
    canvas: [canvas.width, canvas.height], devicePixelRatio,
    avatar_sha256: stage.presentation?.avatar_sha256 || null, processing_version: stage.presentation?.processing_version || null,
    profile: stage.profile, view: stage.view, comparison: stage.comparison,
    nonmanual_available: stage.nonmanualAvailable, three_revision: THREE.REVISION,
    webgl_context_lost: gl.isContextLost()});
})()"""

RENDER_SCRIPT = """(async () => {
  const id = %s, sourceSha = %s;
  const stage = window.__avatarStage, THREE = window.__avatarThree;
  const response = await fetch('/v1/animation/motions/' + encodeURIComponent(id));
  if (!response.ok) throw new Error('motion request failed: ' + response.status);
  const bundle = await response.json();
  if (!(await stage.loadMotion(bundle, id, () => true, sourceSha))) throw new Error('loadMotion refused');
  stage.pause();
  const frames = Math.round(stage.clock.duration * %d);
  const started = performance.now(); const images = [];
  for (let i = 0; i < frames; i++) { stage.seek(i / %d); images.push(stage.renderer.domElement.toDataURL('image/jpeg', %s).split(',')[1]); }
  const info = {duration_s: stage.clock.duration, source_frames: bundle.clip.frames, source_fps: bundle.clip.fps,
    frames, render_ms: +(performance.now() - started).toFixed(1),
    source_motions: (bundle.parents || []).length, nonmanual_enabled: stage.nonmanualEnabled,
    temporal_profile: stage.tracks.temporalProfile, corrected_frames: stage.tracks.corrected,
    review: stage.exportReview()};
  stage.stop();
  const gl = stage.renderer.getContext();
  return JSON.stringify({info, images, context_lost: gl.isContextLost()});
})()"""

STATIC_SCRIPT = """(() => {
  const stage = window.__avatarStage; stage.stop();
  const images = [];
  for (let i = 0; i < 90; i++) { stage.refresh(); images.push(stage.renderer.domElement.toDataURL('image/jpeg', %s).split(',')[1]); }
  return JSON.stringify({info: {frames: images.length, state: 'neutral after stop'}, images});
})()"""


class Browser:
    """Minimal CDP client; one page, events dispatched to ``on_event``."""

    def __init__(self, port, on_event):
        self.port, self.on_event, self.sequence, self.pending = port, on_event, 0, {}

    async def __aenter__(self):
        from websockets.asyncio.client import connect
        targets = json.load(urllib.request.urlopen(f'http://127.0.0.1:{self.port}/json/list'))
        target = next(t for t in targets if t['type'] == 'page')
        self.socket = await connect(target['webSocketDebuggerUrl'], proxy=None, max_size=1_000_000_000)
        self.reader = asyncio.create_task(self._read())
        return self

    async def _read(self):
        async for message in self.socket:
            data = json.loads(message)
            if 'id' in data:
                future = self.pending.pop(data['id'], None)
                if future is not None and not future.done():
                    future.set_result(data)
            elif 'method' in data:
                asyncio.create_task(self.on_event(data))

    async def call(self, method, timeout=900, **params):
        self.sequence += 1
        future = asyncio.get_running_loop().create_future()
        self.pending[self.sequence] = future
        await self.socket.send(json.dumps({'id': self.sequence, 'method': method, 'params': params}))
        response = await asyncio.wait_for(future, timeout)
        if 'error' in response:
            raise RuntimeError(f'{method}: {response["error"]}')
        return response.get('result', {})

    async def value(self, expression, timeout=900):
        result = await self.call('Runtime.evaluate', timeout=timeout, expression=expression,
                                 awaitPromise=True, returnByValue=True)
        if 'exceptionDetails' in result:
            raise RuntimeError(json.dumps(result['exceptionDetails'], ensure_ascii=False)[:600])
        return result['result'].get('value')

    async def __aexit__(self, *errors):
        self.reader.cancel()
        await self.socket.close()


def _write_clip(path, frames):
    import cv2
    import numpy as np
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


def _strip(path, frames):
    """Three thumbnails (first, middle, last) for a visual sanity check."""
    import cv2
    import numpy as np
    pick = [frames[0], frames[len(frames) // 2], frames[-1]]
    tiles = [cv2.imdecode(np.frombuffer(base64.b64decode(f), np.uint8), cv2.IMREAD_COLOR) for f in pick]
    tiles = [cv2.resize(t, (256, 256)) for t in tiles]
    cv2.imwrite(str(path), cv2.hconcat(tiles), [cv2.IMWRITE_JPEG_QUALITY, 85])


async def render(output, limit=None):
    """``limit`` renders only the first assets and leaves the manifest for a later full pass."""
    import httpx
    if (output / 'manifest.json').exists():
        raise ValueError('Use a new output directory')
    async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
        assets = (await client.get(PRODUCT + '/v1/animation/assets')).json()
    ordered = sorted(assets['assets'], key=lambda a: a['id'])
    if limit:
        ordered = ordered[:limit]
    catalog = {a['id']: a for a in assets['assets']}
    (output / 'clips').mkdir(parents=True, exist_ok=True); (output / 'render').mkdir(parents=True, exist_ok=True)
    (output / 'thumbnails').mkdir(parents=True, exist_ok=True)
    loop = asyncio.get_running_loop()
    with tempfile.TemporaryDirectory(prefix='slbridge-avatar-eval-') as directory:
        process = subprocess.Popen(
            [CHROME, '--remote-debugging-port=0', '--user-data-dir=' + directory, '--window-size=800,600',
             '--autoplay-policy=no-user-gesture-required', *CHROME_FLAGS, 'about:blank'],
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
                if state['webgl_context_lost'] or 'NVIDIA' not in str(state['renderer']):
                    raise RuntimeError(f'expected hardware WebGL, got {state}')
                print(json.dumps(dict(renderer=state['renderer'], canvas=state['canvas'], avatar=state['avatar_sha256']),
                                 ensure_ascii=False), flush=True)
                samples = []; references = []
                for index, asset in enumerate(ordered):
                    asset_id = asset['id']; clip = output / 'clips' / f'{asset_id}.mp4'
                    sidecar = output / 'render' / f'{asset_id}.json'
                    if sidecar.exists() and clip.exists():
                        info = read(sidecar)
                    else:
                        started = time.perf_counter()
                        result = json.loads(await browser.value(RENDER_SCRIPT % (
                            json.dumps(asset_id), json.dumps(asset['sha256']), SAMPLE_FPS, SAMPLE_FPS, JPEG_QUALITY)))
                        if result['context_lost']:
                            raise RuntimeError('WebGL context lost while rendering')
                        stats = await loop.run_in_executor(None, _write_clip, clip, result['images'])
                        if stats.pop('frames') != result['info']['frames']:
                            raise RuntimeError(f'{asset_id}: written frame count differs from sampled frames')
                        await loop.run_in_executor(None, _strip, output / 'thumbnails' / f'{asset_id}.jpg', result['images'])
                        info = dict(asset_id=asset_id, planned_frames=round(asset['duration'] * SAMPLE_FPS),
                                    wall_ms=round((time.perf_counter() - started) * 1000, 1), **result['info'], **stats)
                        save(sidecar, info)
                    if info['blank'] or info['frames'] != info['planned_frames']:
                        raise RuntimeError(f'{asset_id}: blank or truncated render {info}')
                    samples.append(dict(sample_id=asset_id, case_id=asset_id, kind='avatar', video=str(clip),
                                        video_sha256=sha(clip), fps=SAMPLE_FPS, frames=info['frames']))
                    references.append(dict(
                        sample_id=asset_id, ref_sentence_upstream=asset['text'], gt_gloss=None,
                        intended_sentence_source='SignBridge action archive, outside CSL-Daily and CE-CSL',
                        motion_review=asset.get('motion_review'), language_review=asset.get('language_review'),
                        quality_warning=asset.get('quality_warning'), source_frames=asset['frames'],
                        source_fps=asset['fps'], duration_s=asset['duration']))
                    print(json.dumps(dict(rendered=asset_id, index=index + 1, of=len(ordered),
                                          frames=info['frames'],
                                          luma=[info['mean_luma_min'], info['mean_luma_max']]), ensure_ascii=False), flush=True)
                if limit:
                    print(json.dumps(dict(stopped_after=limit, manifest_written=False)), flush=True)
                    return
                static = output / 'clips' / 'avatar-static.mp4'
                result = json.loads(await browser.value(STATIC_SCRIPT % JPEG_QUALITY))
                stats = await loop.run_in_executor(None, _write_clip, static, result['images'])
                samples.append(dict(sample_id='avatar-static', case_id='avatar-static', kind='control',
                                    video=str(static), video_sha256=sha(static), fps=SAMPLE_FPS, frames=stats['frames']))
                save(output / 'render/browser.json', dict(state=state, chrome=CHROME, flags=CHROME_FLAGS,
                                                          static_control=stats, sampled_fps=SAMPLE_FPS,
                                                          jpeg_quality=JPEG_QUALITY))
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except Exception:
                process.kill()
    save(output / 'eval/references.json', references, evaluation=True)
    save(output / 'manifest.json', dict(
        protocol='avatar_accuracy_linux_v1', created_at=datetime.now(timezone.utc).isoformat(),
        data_scope='signbridge_archive_motions_rendered_by_v14A_out_of_domain_for_deployed_recogniser',
        archive_sha256=assets.get('archive_sha256'), research_only=assets.get('research_only'),
        samples=samples, llm_assistance=False,
        image_protocol='production_MotionStage_v14A_improved_profile_front_view_sampled_at_30fps_512_square_MP4V',
        realtime_tail_seconds=TAIL_SECONDS, script_sha256=sha(__file__), camera_and_new_signers='NOT_RUN'))


async def run_upload(output):
    import httpx
    manifest = read(output / 'manifest.json')
    await _runtime(output)
    async with httpx.AsyncClient(trust_env=False, timeout=180) as client:
        for sample in manifest['samples']:
            path = output / 'outputs-upload' / f"{sample['case_id']}.json"
            if path.exists():
                continue  # a resumed pass keeps earlier results untouched
            video = Path(sample['video']); assert sha(video) == sample['video_sha256']
            if sample['kind'] != 'control' and sample['frames'] > PRODUCT_UPLOAD_LIMIT_SECONDS * SAMPLE_FPS:
                # The product upload channel refuses clips longer than 15 s (communication.py).
                clip = dict(request_status='not_attempted', reason='exceeds_product_upload_limit', text='')
            else:
                clip = await _upload(client, video, 'avatar-acc-' + sample['case_id'])
            save(path, dict(sample_id=sample['sample_id'], kind=sample['kind'], clip=clip))
            print(json.dumps(dict(case_id=sample['case_id'], status=clip['request_status'], text=clip['text'],
                                  ms=clip.get('http_ms')), ensure_ascii=False), flush=True)


async def run_realtime(output, gap=0.5):
    manifest = read(output / 'manifest.json')
    await _runtime(output, 'runtime-realtime.json')
    save(output / 'realtime-pass.json', dict(gap_seconds=gap, script_sha256=sha(__file__)))
    attempts_log = output / 'realtime-retries.json'
    retries = read(attempts_log) if attempts_log.exists() else []
    for index, sample in enumerate(manifest['samples']):
        path = output / 'outputs-live' / f"{sample['case_id']}.json"
        if path.exists() and read(path)['request_status'] == 'ok':
            continue  # a resumed pass keeps earlier successful results untouched
        if path.exists():
            failed = output / 'outputs-live-failed' / path.name
            serial = 1
            while failed.exists():
                serial += 1
                failed = failed.with_name(f'{path.stem}.{serial}{path.suffix}')
            failed.parent.mkdir(exist_ok=True)
            path.replace(failed)
        await asyncio.sleep(gap)
        video = Path(sample['video']); assert sha(video) == sample['video_sha256']
        live = None
        # Bounded retry of a failed session; every failed attempt is logged.
        for attempt in range(1, LIVE_ATTEMPTS + 1):
            if attempt > 1:
                await asyncio.sleep(RETRY_PAUSE)
            live = await one(sample, LIVE_WS, index + 1, TAIL_SECONDS)
            if live['request_status'] == 'ok':
                break
            retries.append(dict(sample_id=sample['sample_id'], attempt=attempt, error=live.get('error'),
                                sent_frames=live['sent_frames']))
            save(attempts_log, retries)
        save(path, live)
        result = live_result(live)
        print(json.dumps(dict(case_id=sample['case_id'], status=live['request_status'], error=live.get('error'),
                              attempts=attempt, sent=live['sent_frames'], text=result['text'],
                              words=result['predicted_gloss']), ensure_ascii=False), flush=True)
        if live['request_status'] != 'ok':
            raise SystemExit('A live session kept failing; stopping instead of sending more sessions to the service.')


def evaluate(output):
    from experiments.p1.eval import metrics as metrics
    manifest = read(output / 'manifest.json')
    refs = {r['sample_id']: r for r in read(output / 'eval/references.json')}
    rows = []; controls = []; summaries = []
    for sample in manifest['samples']:
        upload = read(output / 'outputs-upload' / f"{sample['case_id']}.json")['clip']
        data = read(output / 'outputs-live' / f"{sample['case_id']}.json")
        live = live_result(data)
        committed = [e for e in data['events'] if e['type'] == 'sentence' and e.get('status') == 'committed']
        summary = next((e for e in reversed(data['events']) if e['type'] == 'summary'), None)
        if sample['kind'] == 'control':
            controls.append(dict(case_id=sample['case_id'], clip=upload, live=live, request_status=data['request_status']))
            continue
        if summary:
            summaries.append(summary)
        ref = refs[sample['sample_id']]; target = metrics.normalize_text(ref['ref_sentence_upstream'])
        render_info = read(output / 'render' / f"{sample['case_id']}.json")
        rows.append(dict(
            sample_id=sample['sample_id'], frames=sample['frames'], fps=SAMPLE_FPS, duration_s=ref['duration_s'],
            ref_sentence_upstream=ref['ref_sentence_upstream'], intended_sentence_exact_upload=metrics.normalize_text(upload['text']) == target,
            intended_sentence_exact_realtime=metrics.normalize_text(live['text']) == target,
            upload=upload, live=live, committed_sentences=[e['text'] for e in committed],
            ready_wait_ms=data.get('ready_wait_ms'), sent_frames=data['sent_frames'], error=data.get('error'),
            render_ms_per_frame=round(render_info['render_ms'] / render_info['frames'], 2),
            review_diagnostics=bool(render_info.get('review', {}).get('diagnostics'))))
    live_ok = all(r['live']['request_status'] == 'ok' for r in rows)

    def pct(values):
        return {f'p{q}': _p([v for v in values if v is not None], q) for q in (50, 95)}

    words = Counter(w for r in rows for w in r['live']['predicted_gloss'])
    # Clips longer than 15 s cannot go through the product upload channel; the one that was
    # attempted before this rule existed (24 s) was refused with an HTTP error and counts the same.
    def upload_skipped(r):
        return r['upload']['request_status'] == 'not_attempted' or r['upload']['request_status'] == 'error'
    uploaded = [r for r in rows if not upload_skipped(r)]
    summary = dict(
        n=len(rows), data_scope=manifest['data_scope'], llm_assistance=False,
        caveat='archive sentences are outside both CSL-Daily and CE-CSL; the deployed CSL-Daily recogniser meets them '
               'out of domain and no reference gloss exists. Counts below describe the pipeline, not avatar correctness.',
        render=read(output / 'render/browser.json')['state']['renderer'],
        clips_over_15s=sum(r['duration_s'] > PRODUCT_UPLOAD_LIMIT_SECONDS for r in rows),
        upload=dict(
            applicable=len(uploaded), over_upload_limit=len(rows) - len(uploaded),
            request_ok=sum(r['upload']['request_status'] == 'ok' for r in uploaded),
            nonempty=sum(bool(r['upload']['text']) for r in uploaded),
            intended_sentence_exact=sum(r['intended_sentence_exact_upload'] for r in uploaded)),
        realtime=dict(
            request_ok=sum(r['live']['request_status'] == 'ok' for r in rows),
            with_final_words=sum(bool(r['live']['predicted_gloss']) for r in rows),
            with_sentence=sum(bool(r['live']['text']) for r in rows),
            intended_sentence_exact=sum(r['intended_sentence_exact_realtime'] for r in rows),
            with_not_exactly_one_committed_sentence=sum(len(r['committed_sentences']) != 1 for r in rows)),
        top_realtime_words=words.most_common(15),
        latency_ms=dict(
            upload_http=pct([r['upload']['http_ms'] for r in uploaded if r['upload']['request_status'] == 'ok']),
            realtime_first_word=pct([r['live']['first_word_ms'] for r in rows]),
            realtime_ready_wait=pct([r['ready_wait_ms'] for r in rows]),
            realtime_last_sentence_extra_after_source_end=pct([r['live']['extra_after_source_end_ms'] for r in rows]),
            realtime_pose_per_frame=pct([s['timings']['pose_ms']['mean_ms'] for s in summaries])),
        realtime_frames_sent=sum(r['sent_frames'] for r in rows),
        realtime_frames_expected=sum(r['frames'] + round(TAIL_SECONDS * r['fps']) for r in rows),
        realtime_dropped_input_frames=sum(s['dropped_input_frames'] for s in summaries),
        failed_live_attempts=read(output / 'realtime-retries.json') if (output / 'realtime-retries.json').exists() else [],
        controls=controls, camera_and_new_signers='NOT_RUN', human_review='NOT_RUN')
    save(output / 'eval/records.json', rows, evaluation=True)
    save(output / 'eval/summary.json', summary, evaluation=True)
    with (output / 'eval/comparison.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['asset_id', 'intended_sentence', 'seconds', 'upload_text', 'realtime_words', 'realtime_text',
                         'motion_review', 'quality_warning', 'video'])
        for r in rows:
            ref = refs[r['sample_id']]
            writer.writerow([r['sample_id'], r['ref_sentence_upstream'], r['duration_s'], r['upload']['text'],
                             ' '.join(r['live']['predicted_gloss']), r['live']['text'], ref['motion_review'],
                             ref['quality_warning'], Path(next(s['video'] for s in manifest['samples']
                                                               if s['sample_id'] == r['sample_id'])).name])
    print(json.dumps({k: v for k, v in summary.items() if k != 'controls'}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=['render', 'run-upload', 'run-realtime', 'evaluate'])
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/avatar-accuracy-linux-20261123')
    parser.add_argument('--limit', type=int, help='render phase only: first N assets, no manifest')
    args = parser.parse_args(); output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'artifacts'):
        parser.error('Use an artifact directory')
    if args.phase == 'render':
        asyncio.run(render(output, args.limit))
    elif args.phase == 'run-upload':
        asyncio.run(run_upload(output))
    elif args.phase == 'run-realtime':
        asyncio.run(run_realtime(output))
    else:
        evaluate(output)
