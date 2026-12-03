"""Pre-generate demo sentences so the live demo hits the result cache and starts in seconds.

Run while the product service is up (default http://127.0.0.1:8879). Sentences are read
one per line from --text-file; lines starting with '#' are ignored.
"""
import argparse
import json
from pathlib import Path
import time
import urllib.error
import urllib.request


def request_json(url, payload=None, timeout=30):
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    headers = {} if payload is None else {'Content-Type': 'application/json'}
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method='GET' if payload is None else 'POST')
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:8879')
    parser.add_argument('--seconds', type=int, default=4)
    parser.add_argument('--text-file', default='scripts/demo_sentences.txt')
    parser.add_argument('--out', default='artifacts/linux-runtime/demo-clips.json')
    parser.add_argument('--timeout', type=int, default=600)
    args = parser.parse_args()

    lines = Path(args.text_file).read_text(encoding='utf-8').splitlines()
    texts = [line.strip() for line in lines if line.strip() and not line.strip().startswith('#')]
    if not texts:
        raise SystemExit('没有可预生成的句子')

    results = []
    for text in texts:
        started = time.monotonic()
        try:
            job = request_json(args.base + '/v1/animation/generation/jobs',
                               {'text': text, 'seconds': args.seconds})
        except urllib.error.HTTPError as error:
            detail = error.read().decode('utf-8', 'replace')[:200]
            results.append({'text': text, 'seconds': args.seconds, 'state': 'submit_failed',
                            'error': '%d %s' % (error.code, detail)})
            print('[FAIL] %s -> %s' % (text, detail), flush=True)
            continue
        job_id = job['job_id']
        cached = job.get('state') == 'complete'
        state = job
        while state.get('state') not in ('complete', 'failed', 'cancelled') \
                and time.monotonic() - started < args.timeout:
            time.sleep(5)
            state = request_json(args.base + '/v1/animation/generation/jobs/' + job_id)
        elapsed = time.monotonic() - started
        entry = {'text': text, 'seconds': args.seconds, 'job_id': job_id,
                 'state': state.get('state'), 'phase': state.get('phase'),
                 'motion_url': state.get('motion_url'),
                 'quality_warning': state.get('quality_warning'),
                 'elapsed_seconds': round(elapsed, 1), 'cache_hit': cached}
        results.append(entry)
        print('[%s] %s | %.1fs | cache=%s | %s' % (entry['state'], text, elapsed, cached,
                                                   entry['motion_url']), flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    done = sum(1 for item in results if item.get('state') == 'complete')
    print('完成 %d / %d，清单写入 %s' % (done, len(results), out), flush=True)


if __name__ == '__main__':
    main()