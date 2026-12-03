"""Drive the real product page in headless Chrome over CDP.

Loads each video through the page's own "选择视频" file input, starts the live
session, waits for it to stop, then exports the browser-side ``__cslRtDump()``.
No demo catalog, no service restart, no extra npm package.
"""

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
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = REPO_ROOT


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def http_json(url, method='GET'):
    request = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode('utf-8'))


def page_target(port):
    for item in http_json(f'http://127.0.0.1:{port}/json/list'):
        if item.get('type') == 'page':
            return item['webSocketDebuggerUrl']
    raise RuntimeError('No page target in headless Chrome')


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.next_id = 0

    async def send(self, method, params=None):
        self.next_id += 1
        message_id = self.next_id
        await self.ws.send(json.dumps(dict(id=message_id, method=method, params=params or {})))
        while True:
            reply = json.loads(await asyncio.wait_for(self.ws.recv(), 30))
            if reply.get('id') == message_id:
                if 'error' in reply:
                    raise RuntimeError(f"{method}: {reply['error']}")
                return reply.get('result', {})
            if reply.get('method') == 'Runtime.exceptionThrown':
                raise RuntimeError(f"page exception: {reply['params'].get('exceptionDetails', {}).get('text')}")

    async def evaluate(self, expression):
        result = await self.send('Runtime.evaluate', dict(expression=expression, returnByValue=True))
        value = result.get('result', {})
        if value.get('subtype') == 'error':
            raise RuntimeError(f"evaluate failed: {value.get('description')}")
        return value.get('value')


async def wait_until(cdp, expression, predicate, deadline, interval=0.2):
    while time.monotonic() < deadline:
        value = await cdp.evaluate(expression)
        if predicate(value):
            return value
        await asyncio.sleep(interval)
    return None


def ensure_media(sample, media_dir, ffmpeg):
    source = str(Path(sample['video']).resolve())
    if not media_dir:
        return source
    destination = Path(media_dir) / f"{sample['sample_id']}.mp4"
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', source,
                        '-an', '-c:v', 'libx264', '-threads', '1', '-preset', 'fast',
                        '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
                        str(destination)], check=True)
    return str(destination)


async def play_one(cdp, sample, extra_seconds, media_dir, ffmpeg):
    video = ensure_media(sample, media_dir, ffmpeg)
    duration = (sample['frames'] / sample['fps']) if sample.get('fps') else 10
    await cdp.evaluate('__cslRtClear()')
    payload = base64.b64encode(Path(video).read_bytes()).decode()
    expression = ("(()=>{const bin=atob('" + payload + "');"
                  "const bytes=new Uint8Array(bin.length);"
                  "for(let i=0;i<bin.length;i++)bytes[i]=bin.charCodeAt(i);"
                  "const file=new File([bytes],'probe.mp4',{type:'video/mp4'});"
                  "const dt=new DataTransfer();dt.items.add(file);"
                  "const input=document.getElementById('file');"
                  "input.files=dt.files;"
                  "input.dispatchEvent(new Event('change'));"
                  "return input.files.length;})()")
    if await cdp.evaluate(expression) != 1:
        raise RuntimeError('File input injection failed')
    start = await wait_until(cdp, "document.getElementById('start').disabled", lambda v: v is False,
                             time.monotonic() + 20)
    if start is None:
        raise RuntimeError('Start button stayed disabled after selecting the file')
    await cdp.evaluate("document.getElementById('start').click()")
    clicked = time.monotonic()
    deadline = clicked + duration + extra_seconds
    status_log = []
    status = None
    while time.monotonic() < deadline:
        text = await cdp.evaluate("document.getElementById('status').textContent")
        video_state = await cdp.evaluate(
            "JSON.stringify({rs:document.getElementById('video').readyState,"
            "err:document.getElementById('video').error&&document.getElementById('video').error.code||null,"
            "dur:document.getElementById('video').duration,"
            "start_disabled:document.getElementById('start').disabled,"
            "stop_disabled:document.getElementById('stop').disabled})")
        last = await cdp.evaluate(
            "__cslRtDump()?JSON.parse(__cslRtDump()).filter(e=>e.kind==='ui').slice(-1)[0]?.status||null:null")
        status_log.append(dict(t=round(time.monotonic() - clicked, 2), text=text,
                               video=json.loads(video_state) if video_state else None, ui=last))
        if last in {'stopped', 'error'}:
            status = last
            break
        await asyncio.sleep(0.5)
    if status is None:
        raise RuntimeError('Live session did not stop before the deadline')
    dump = json.loads(await cdp.evaluate('__cslRtDump()'))
    return dict(sample_id=sample['sample_id'], kind=sample.get('kind'), video=video,
                fps=sample.get('fps'), frames=sample.get('frames'), final_status=status,
                status_log=status_log, dump=dump)


async def run(args):
    source = read(Path(args.source_run) / 'manifest.json')
    samples = [s for s in source['samples'] if s['kind'] == 'positive']
    if args.limit:
        samples = samples[:args.limit]
    samples += [s for s in source['samples'] if s['kind'] != 'positive']
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    profile = tempfile.mkdtemp(prefix='csl-cdp-')
    chrome = subprocess.Popen([
        args.chrome, '--headless=new', '--no-sandbox', '--disable-gpu',
        f'--remote-debugging-port={args.port}', f'--user-data-dir={profile}', 'about:blank'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                http_json(f'http://127.0.0.1:{args.port}/json/version')
                break
            except Exception:
                await asyncio.sleep(0.2)
        else:
            raise RuntimeError('Headless Chrome did not start')
        from websockets.asyncio.client import connect
        async with connect(page_target(args.port), max_size=None, proxy=None) as ws:
            cdp = CDP(ws)
            await cdp.evaluate('1+1')
            await cdp.evaluate('document.title')
            await cdp.send('Page.enable')
            await cdp.send('Page.navigate', dict(url=args.base_url + '/communicate/realtime.html'))
            await asyncio.sleep(2)
            print(json.dumps(dict(title=await cdp.evaluate('document.title'),
                                  dump=await cdp.evaluate('typeof __cslRtDump'))), flush=True)
            ready = await wait_until(cdp, "document.getElementById('connection').textContent",
                                     lambda v: bool(v) and '离线' not in str(v), time.monotonic() + 15)
            if ready is None:
                raise RuntimeError('Product page did not report a live service')
            results = []
            for sample in samples:
                try:
                    await cdp.send('Page.navigate', dict(url=args.base_url + '/communicate/realtime.html'))
                    await asyncio.sleep(2.5)
                    row = await play_one(cdp, sample, args.extra_seconds, args.media_dir, args.ffmpeg)
                except Exception as error:
                    import traceback
                    traceback.print_exc()
                    row = dict(sample_id=sample['sample_id'], kind=sample.get('kind'),
                               video=sample.get('video'), error=f'{type(error).__name__}: {error}')
                results.append(row)
                save(output / 'outputs' / f"{sample['sample_id']}.json", row)
                print(json.dumps(dict(sample_id=row['sample_id'], status=row.get('final_status'),
                                      error=row.get('error'),
                                      events=len(row.get('dump') or [])), ensure_ascii=False), flush=True)
            save(output / 'manifest.json', dict(protocol='browser_cdp_file_replay_v1',
                                                base_url=args.base_url,
                                                source_manifest_sha256=read(Path(args.source_run) / 'manifest.json').get('script_sha256'),
                                                chrome=args.chrome, samples=[s['sample_id'] for s in samples],
                                                note='headless Chrome, real product page, __cslRtDump export'))
            print(json.dumps(dict(completed=sum(1 for r in results if not r.get('error')), n=len(results))))
    finally:
        chrome.terminate()
        try:
            chrome.wait(timeout=10)
        except subprocess.TimeoutExpired:
            chrome.kill()



if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-run', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--base-url', default='https://127.0.0.1:8879')
    parser.add_argument('--chrome', default='google-chrome')
    parser.add_argument('--port', type=int, default=9222)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--extra-seconds', type=float, default=25)
    parser.add_argument('--ffmpeg', default='/media/dglguser/datadisk/software/anaconda3/envs/rd4ad/bin/ffmpeg')
    parser.add_argument('--media-dir', type=Path,
                        help='H264 transcoded inputs; Chrome cannot decode the mp4v originals')
    args = parser.parse_args()
    args.output = args.output.resolve()
    asyncio.run(run(args))