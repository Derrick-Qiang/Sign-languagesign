"""演示候选句构建：多位签者都识别正确的训练句清单（2026-11-26）。

目的：为现场演示选句提供数据依据。从本地 CSL-Daily train 划分中选出"日常长度、
有 >=3 位签者、可裁剪"的句子，把每位签者的版本都走一遍产品上传链路，只保留
**所有签者版本整句逐字一致**的句子——多位签者都稳的句子，换现场签者更可能还稳。

阶段（顺序执行，评测前不打开参考文本）：
  select   从 2026-11-23 的 inventory（视频/姿态完整性已核验）按规则抽 300 句，
           并行写出 512 方形裁剪片段（write_clip 与训练集评测同协议）
  upload   每个片段经产品桥接 POST /v1/communication/recognitions（可续跑）
  evaluate 打开参考文本做整句一致判定，输出逐句结果与推荐清单

产物：artifacts/demo-candidates-20261126/（manifest / outputs / eval /），
推荐清单 eval/candidates.md。这是内容选材测量，不是模型泛化结论，也不含摄像头/新签者。
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
import asyncio
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = REPO_ROOT
from scripts.diagnostics.validate_realtime_pipeline import read, save, sha
from scripts.evaluate_train_accuracy_linux import load_annotations, _source_usable
from scripts.validate_training_application import write_clip

INVENTORY = ROOT / 'artifacts/train-accuracy-linux-20261123/inventory.json'
ANNOTATION_SHA = ROOT / 'artifacts/train-accuracy-linux-20261123/inventory.json'
OUTPUT = ROOT / 'artifacts/demo-candidates-20261126'
PRODUCT = 'http://127.0.0.1:8879'
SEED = 20261126
TARGET_SENTENCES = 300
MIN_SIGNERS = 3
TEXT_MIN, TEXT_MAX = 6, 18
SPAN_MIN, SPAN_MAX = 45, 240


def select():
    import cv2
    if (OUTPUT / 'manifest.json').exists():
        raise ValueError('use a fresh output directory')
    rows = read(INVENTORY)['rows']
    assert read(INVENTORY)['annotation_sha256'] == read(ANNOTATION_SHA)['annotation_sha256']
    train = load_annotations('train')
    by_sentence = defaultdict(list)
    for row in rows:
        by_sentence[row['sample_id'].split('_')[0]].append(row)
    rng = random.Random(SEED)
    pool = []
    checked = 0
    for sentence_id, versions in sorted(by_sentence.items()):
        if len(versions) < MIN_SIGNERS:
            continue
        text = train[versions[0]['sample_id']]['text']
        clean = re.sub(r'\s', '', text)
        if not TEXT_MIN <= len(clean) <= TEXT_MAX:
            continue
        if any(not (SPAN_MIN <= v['span'] <= SPAN_MAX) for v in versions):
            continue
        usable = [v for v in versions if _source_usable(v)]
        if len(usable) != len(versions):
            continue
        checked += 1
        pool.append(dict(sentence_id=sentence_id, text_length=len(clean), versions=[
            dict(sample_id=v['sample_id'], signer=v['signer'], start=v['start'], end=v['end'], span=v['span'])
            for v in usable]))
    rng.shuffle(pool)
    chosen = pool[:TARGET_SENTENCES]
    samples = []
    outputs = OUTPUT / 'inputs'
    outputs.mkdir(parents=True, exist_ok=True)
    jobs = []
    for entry in chosen:
        for v in entry['versions']:
            target = outputs / f"{v['sample_id']}.mp4"
            v['clip'] = str(target)
            jobs.append((ROOT / 'data/csl-daily/raw-video' / f"{v['sample_id']}.mp4", target, v['start'], v['end'], v))
    def cut(job):
        source, target, start, end, v = job
        info, _ = write_clip(source, target, start, end)
        return v['sample_id'], info
    with ThreadPoolExecutor(max_workers=8) as pool_exec:
        for sample_id, info in pool_exec.map(cut, jobs):
            v = next(x for e in chosen for x in e['versions'] if x['sample_id'] == sample_id)
            v.update(fps=info['fps'], frames=info['frames'], clip_sha256=sha(Path(v['clip'])))
    save(OUTPUT / 'manifest.json', dict(
        protocol='demo-candidates-linux-v1', created_at=datetime.now(timezone.utc).isoformat(),
        seed=SEED, target=TARGET_SENTENCES, min_signers=MIN_SIGNERS,
        text_length=[TEXT_MIN, TEXT_MAX], span_frames=[SPAN_MIN, SPAN_MAX],
        inventory_sha256=sha(INVENTORY), inventory_rows=len(rows),
        eligible_sentences=checked, chosen=len(chosen), clips=len(jobs),
        samples=chosen, llm_assistance=False,
        note='selection uses text length and metadata only; reference text is joined only in evaluate'))
    print(json.dumps(dict(eligible=checked, chosen=len(chosen), clips=len(jobs))), flush=True)


async def upload():
    manifest = read(OUTPUT / 'manifest.json')
    out_dir = OUTPUT / 'outputs'
    out_dir.mkdir(parents=True, exist_ok=True)
    import httpx
    done = 0
    async with httpx.AsyncClient(trust_env=False, timeout=180) as client:
        for index, entry in enumerate(manifest['samples']):
            for v in entry['versions']:
                path = out_dir / f"{v['sample_id']}.json"
                if path.exists():
                    continue
                clip = Path(v['clip'])
                assert sha(clip) == v['clip_sha256']
                started = time.perf_counter()
                response = await client.post(
                    PRODUCT + '/v1/communication/recognitions',
                    params=dict(sign_language='csl', request_id='cand-' + v['sample_id'], filename='clip.mp4'),
                    content=clip.read_bytes(), headers={'Content-Type': 'video/mp4'})
                if response.status_code != 200:
                    record = dict(request_status='error', http_status=response.status_code, text='')
                else:
                    data = response.json()
                    record = dict(request_status='ok', text=data.get('text', ''),
                                  http_ms=round((time.perf_counter() - started) * 1000))
                path.write_text(json.dumps(record, ensure_ascii=False))
                done += 1
            if (index + 1) % 20 == 0:
                print(json.dumps(dict(sentences=index + 1, uploads=done)), flush=True)
    print(json.dumps(dict(uploads_written=done)), flush=True)


def sha_of_outputs(directory):
    """Aggregate digest over every output record, sorted by name."""
    import hashlib
    digest = hashlib.sha256()
    for path in sorted(directory.glob('*.json')):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def evaluate():
    from experiments.p1.eval.metrics import normalize_text
    import unicodedata
    train = load_annotations('train')
    manifest = read(OUTPUT / 'manifest.json')
    relaxed = lambda t: re.sub(r'[，。！？,.!?；;：:、\s]', '', unicodedata.normalize('NFKC', str(t)))
    sentences = []
    for entry in manifest['samples']:
        reference = train[entry['versions'][0]['sample_id']]['text']
        rows = []
        for v in entry['versions']:
            record = json.loads((OUTPUT / 'outputs' / f"{v['sample_id']}.json").read_text())
            rows.append(dict(sample_id=v['sample_id'], signer=v['signer'], span=v['span'],
                             status=record['request_status'], text=record.get('text', ''),
                             exact=record['request_status'] == 'ok'
                                  and normalize_text(record.get('text', '')) == normalize_text(reference),
                             relaxed=record['request_status'] == 'ok'
                                     and relaxed(record.get('text', '')) == relaxed(reference)))
        sentences.append(dict(
            sentence_id=entry['sentence_id'], reference=reference, text_length=entry['text_length'],
            signers=len(rows), exact_count=sum(r['exact'] for r in rows),
            relaxed_count=sum(r['relaxed'] for r in rows), rows=rows,
            all_exact=all(r['exact'] for r in rows),
            all_relaxed=all(r['relaxed'] for r in rows)))
    exact_all = [s for s in sentences if s['all_exact']]
    relaxed_all = [s for s in sentences if s['all_relaxed'] and not s['all_exact']]
    save(OUTPUT / 'eval/summary.json', dict(
        sentences=len(sentences), versions=sum(s['signers'] for s in sentences),
        exact_versions=sum(s['exact_count'] for s in sentences),
        sentences_all_exact=len(exact_all), sentences_all_relaxed_only=len(relaxed_all),
        inputs=dict(manifest_sha256=sha(OUTPUT / 'manifest.json'),
                    outputs_aggregated_sha256=sha_of_outputs(OUTPUT / 'outputs'),
                    script_sha256=sha(__file__)), evaluation=True))
    lines = ['# 演示候选句（多位签者版本全部识别正确）', '',
             f'- 生成时间：{datetime.now():%Y-%m-%d %H:%M}',
             f'- 规则：{len(sentences)} 个候选句 × 每句 {MIN_SIGNERS}–4 位数据集签者，走产品上传链路；'
             f'整句逐字一致（含标点）全部正确才入选。',
             f'- 结果：**{len(exact_all)} 句全部签者一致**；另有 {len(relaxed_all)} 句仅标点差异。',
             f'- 边界：这是数据集签者 + 文件上传的结果，**不是现场签者/摄像头结论**；现场签者仍须彩排验证。',
             '']
    for index, s_ in enumerate(sorted(exact_all, key=lambda x: (x['text_length'], x['sentence_id'])), 1):
        signers = ','.join(sorted(r['signer'] for r in s_['rows']))
        lines.append(f"{index}. {s_['reference']}　（{s_['signers']} 位签者：{signers}；{s_['text_length']} 字）")
    if relaxed_all:
        lines += ['', '## 仅标点差异（备选）', '']
        for s_ in sorted(relaxed_all, key=lambda x: (x['text_length'], x['sentence_id'])):
            wrong = next(r for r in s_['rows'] if not r['exact'])
            lines.append(f"- {s_['reference']}　（输出：{wrong['text']}）")
    (OUTPUT / 'eval/candidates.md').write_text('\n'.join(lines), encoding='utf-8')
    save(OUTPUT / 'eval/results.json', dict(sentences=sentences), evaluation=True)
    print(json.dumps(dict(sentences=len(sentences), all_exact=len(exact_all),
                          relaxed_only=len(relaxed_all),
                          exact_version_rate=round(sum(s['exact_count'] for s in sentences)
                                                   / sum(s['signers'] for s in sentences), 3))), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['select', 'upload', 'evaluate'])
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.stage == 'upload':
        asyncio.run(upload())
    else:
        globals()[args.stage]()
