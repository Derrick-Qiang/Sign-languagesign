"""演示前自检脚本：一条命令验证识别服务与实时链路可用。

检查项（全部通过 exit 0，任一失败 exit 1）：
  1. 识别服务健康与模型身份（/v3/models：model_id、checkpoint SHA、state=ready）
  2. 实时通道配置（/v3/realtime：enabled/ready、pipeline id、SLRT checkpoint、queue_frames）
  3. 状态查询延迟（/v3/models 与产品 /v1/communication/recognition 各 3 次，最长 <= 1 s）
  4. 产品页与识别就绪（/communicate/ HTTP 200、/v1/communication/recognition ready）
  5. 实时链路暖机 + 验证：连续 3 个单句会话经产品桥接，要求全部完成、无 overload、
     每句都出句末中文且在片段结束后 5 秒内、首词 <= 3 秒

用法：
  python scripts/pre_demo_check.py                     # 全部检查
  python scripts/pre_demo_check.py --skip-live         # 只做 1-4（不消耗模型负载）
  python scripts/pre_demo_check.py --clip <path.mp4>   # 指定暖机片段（默认用仓库自带训练片段）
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
from pathlib import Path
import sys
import time

ROOT = REPO_ROOT
DEFAULT_CLIP = ROOT / 'artifacts/train-accuracy-linux-20261123/inputs/S000003_P0004_T00.mp4'
UNI_SHA = '73bea87a9603f719b4f4a481a3a1a5ed24e7e5f7b81afd14ef498c40469c1a6c'
SLRT_SHA = 'e9fdd3a66d9667e7685c2b1437c67b8cbc9e45d2562730f04c0226717b7cbd4d'
PIPELINE_ID = 'slrt-pause-unisign-v1'
FAILURES = []


def check(name: str, ok: bool, detail: str = '') -> bool:
    mark = 'PASS' if ok else 'FAIL'
    print(f'[{mark}] {name}' + (f' — {detail}' if detail else ''), flush=True)
    if not ok:
        FAILURES.append(name)
    return ok


async def timed_get(client, url, timeout=30):
    started = time.perf_counter()
    try:
        response = await client.get(url, timeout=timeout)
        return response.status_code, (time.perf_counter() - started) * 1000, response
    except Exception as error:
        return None, (time.perf_counter() - started) * 1000, error


async def live_session(clip: Path, epoch: int, base_url: str, *, tail_seconds=1.2):
    """Send one clip as a paced live session; return a compact summary."""
    import cv2
    from websockets.asyncio.client import connect
    parsed = base_url.split('//', 1)[1]
    ws_url = 'ws://' + parsed.split('/', 1)[0] + '/v1/communication/realtime'
    capture = cv2.VideoCapture(str(clip))
    if not capture.isOpened():
        raise RuntimeError(f'cannot open warmup clip: {clip}')
    fps = float(capture.get(cv2.CAP_PROP_FPS)) or 30.0
    frames = []
    while True:
        ok, image = capture.read()
        if not ok:
            break
        ok, encoded = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not ok:
            raise RuntimeError('JPEG encode failed')
        frames.append(encoded)
    capture.release()
    if not 10 <= fps <= 30 or not frames:
        raise RuntimeError(f'warmup clip unusable: fps={fps} frames={len(frames)}')
    events = []
    error = None
    async with connect(ws_url, proxy=None, max_size=262144, max_queue=64) as socket:
        await socket.send(json.dumps(dict(type='start', protocol='csl-realtime-v1',
                                          sign_language='csl', source_epoch=epoch, fps=fps)))
        ready = json.loads(await asyncio.wait_for(socket.recv(), 60))
        if ready.get('type') != 'ready':
            raise RuntimeError(f'live not ready: {json.dumps(ready)[:200]}')
        started = time.perf_counter()

        async def receive():
            while True:
                value = json.loads(await socket.recv())
                value['received_ms'] = (time.perf_counter() - started) * 1000
                events.append(value)
                if value['type'] in {'finished', 'stopped', 'error'}:
                    return
        receiver = asyncio.create_task(receive())
        for index, encoded in enumerate(frames):
            due = started + index / fps
            await asyncio.sleep(max(0, due - time.perf_counter()))
            await socket.send(json.dumps(dict(
                type='frame', index=index, timestamp=index / fps, source_epoch=epoch,
                capture_ms=(time.perf_counter() - started) * 1000,
                jpeg=base64.b64encode(bytes(encoded)).decode('ascii'))))
        duration = len(frames) / fps
        for offset in range(int(round(tail_seconds * fps))):
            if receiver.done():
                break
            stamp = duration + offset / fps
            await asyncio.sleep(max(0, started + stamp - time.perf_counter()))
            await socket.send(json.dumps(dict(
                type='frame', index=len(frames) + offset, timestamp=stamp, source_epoch=epoch,
                capture_ms=(time.perf_counter() - started) * 1000,
                jpeg=base64.b64encode(bytes(frames[-1])).decode('ascii'))))
        if not receiver.done():
            await socket.send(json.dumps({'type': 'finish'}))
        try:
            await asyncio.wait_for(receiver, 60)
        except asyncio.TimeoutError:
            error = 'session did not finish in 60s'
    terminal = next((e for e in reversed(events) if e['type'] in {'finished', 'stopped', 'error'}), None)
    words = [e for e in events if e['type'] == 'word']
    sentences = [e for e in events if e['type'] == 'sentence' and e.get('status') == 'committed']
    return dict(error=error or (terminal or {}).get('code') if (terminal or {}).get('type') != 'finished' else error,
                finished=bool(terminal and terminal['type'] == 'finished'),
                first_word_s=round(words[0]['received_ms'] / 1000, 2) if words else None,
                sentence_after_end_s=(round(sentences[-1]['received_ms'] / 1000 - duration, 2)
                                      if sentences else None),
                text=sentences[-1].get('text', '') if sentences else '')


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', default='http://127.0.0.1:8879')
    parser.add_argument('--recognition', default='http://127.0.0.1:8765')
    parser.add_argument('--clip', type=Path, default=DEFAULT_CLIP)
    parser.add_argument('--expected-queue', type=int, default=32)
    parser.add_argument('--skip-live', action='store_true')
    args = parser.parse_args()
    started = time.perf_counter()
    print(f'演示前自检 {time.strftime("%Y-%m-%d %H:%M:%S")}  product={args.product} recognition={args.recognition}')
    import httpx
    async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
        status_code, ms, response = await timed_get(client, args.recognition + '/v3/models')
        models = response.json() if status_code == 200 else None
        check('识别服务 /v3/models 可达', status_code == 200, f'{ms:.0f} ms' if status_code else str(response))
        caps = (models or {}).get('capabilities', {}).get('csl', {})
        state = ((models or {}).get('status', {}).get('csl', {}) or {}).get('state')
        check('模型身份', caps.get('model_id') == 'uni-sign-csl-daily-pose-only-182913ca'
              and caps.get('model_version') == UNI_SHA and state in {'ready', 'inferencing'},
              f"model={caps.get('model_id')} version_ok={caps.get('model_version') == UNI_SHA} state={state}")

        status_code, ms, response = await timed_get(client, args.recognition + '/v3/realtime')
        live = response.json() if status_code == 200 else {}
        limits = live.get('limits', {})
        pipeline = live.get('pipeline', {})
        check('实时通道配置', live.get('enabled') and live.get('ready')
              and pipeline.get('id') == PIPELINE_ID
              and pipeline.get('slrt_checkpoint_sha256') == SLRT_SHA
              and limits.get('queue_frames') == args.expected_queue,
              f"pipeline={pipeline.get('id')} queue={limits.get('queue_frames')} "
              f"slrt_ok={pipeline.get('slrt_checkpoint_sha256') == SLRT_SHA}")

        latencies = []
        for _ in range(3):
            status_code, ms, _ = await timed_get(client, args.recognition + '/v3/models')
            latencies.append(ms)
        for _ in range(3):
            status_code, ms, _ = await timed_get(client, args.product + '/v1/communication/recognition')
            latencies.append(ms)
        worst = max(latencies)
        check('状态查询延迟（6 次）', worst < 1000, f'最长 {worst:.0f} ms')

        status_code, ms, response = await timed_get(client, args.product + '/communicate/')
        check('产品页 HTTP', status_code == 200, f'{status_code} {ms:.0f} ms')
        status_code, ms, response = await timed_get(client, args.product + '/v1/communication/recognition')
        ready = response.json() if status_code == 200 else {}
        check('产品侧识别就绪', bool(ready.get('ready')) and not ready.get('busy'),
              f"ready={ready.get('ready')} busy={ready.get('busy')}")

        if args.skip_live:
            print('（--skip-live：跳过实时链路验证）', flush=True)
        else:
            clip = args.clip
            if not clip.is_file():
                check('暖机片段存在', False, f'{clip} 不存在——用 --clip 指定一个 512x512 MP4')
            else:
                for epoch in (1, 2, 3):
                    summary = await live_session(clip, epoch, args.product)
                    ok = (summary['finished'] and not summary['error']
                          and summary['first_word_s'] is not None and summary['first_word_s'] <= 3
                          and summary['sentence_after_end_s'] is not None
                          and summary['sentence_after_end_s'] <= 5)
                    check(f'实时会话 #{epoch}', ok,
                          f"finished={summary['finished']} 首词={summary['first_word_s']}s "
                          f"句末+{summary['sentence_after_end_s']}s text={summary['text'][:14]!r}")
    elapsed = time.perf_counter() - started
    if FAILURES:
        print(f'\n结果：未通过（{len(FAILURES)} 项）：{"、".join(FAILURES)}；用时 {elapsed:.0f} s', flush=True)
        raise SystemExit(1)
    print(f'\n结果：全部通过；用时 {elapsed:.0f} s', flush=True)


if __name__ == '__main__':
    asyncio.run(main())
