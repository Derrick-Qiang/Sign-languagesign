"""Rejection-signal probe: can the sentence model's own score tell a wrong answer from a right one?

Motivation (2026-11-24): when the model does not understand a clip it still emits a
fluent, unrelated sentence. Before proposing any "uncertain" marker for the demo, this
measures whether such outputs are separable at all.

Groups, all through the production upload path (RTMPose on the 512 clip, then Uni-Sign
beam search with the service's own settings):
  train    the frozen 200 seen training sentences + 2 still/black controls
  test     an unseen CSL-Daily test-split draw under the same eligibility rule and
           the same per-signer seeded selection as the train draw
  avatar   the 100 avatar-motion clips (motion outside the training domain)
References are opened only by ``evaluate``. No product code changes: scores are read by
wrapping ``generate`` on this process's own copy of the pinned mT5.

stages: prepare -> infer -> evaluate
"""
from __future__ import annotations

import sys as _script_sys
from pathlib import Path as _ScriptPath

if not __package__:
    _script_sys.path.insert(0, str(_ScriptPath(__file__).resolve().parents[2]))

from scripts._entry import REPO_ROOT

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import sys
import time
import zipfile

ROOT = REPO_ROOT
from scripts.diagnostics.validate_realtime_pipeline import read, save, sha
from scripts.evaluate_train_accuracy_linux import (
    ANNOTATIONS, MIN_SPAN, MAX_SPAN, POSE_ARCHIVE, VIDEOS, _pose_members, _source_usable,
    crop_interval, load_annotations, pose_static)
from scripts.validate_training_application import write_clip

TRAIN = ROOT / 'artifacts/train-accuracy-linux-20261123'
AVATAR = ROOT / 'artifacts/avatar-accuracy-linux-20261123'
BUNDLE = ROOT / 'artifacts/linux-runtime/unisign-pose'
SEED = 20261124
UNI_SHA = '73bea87a9603f719b4f4a481a3a1a5ed24e7e5f7b81afd14ef498c40469c1a6c'
SCORE_KIND = 'length_penalized_beam_log_score_not_correctness_probability'


def prepare(output, per_signer):
    import numpy as np
    if (output / 'manifest.json').exists():
        raise ValueError('Use a new output directory')
    train, dev, test = load_annotations('train'), load_annotations('dev'), load_annotations('test')
    assert not set(train) & set(test) and not set(dev) & set(test)
    buckets = defaultdict(list); stats = Counter()
    with zipfile.ZipFile(POSE_ARCHIVE) as archive:
        members = _pose_members(archive)
        for name, record in sorted(test.items()):
            if not (VIDEOS / f'{name}.mp4').is_file():
                stats['missing_video'] += 1; continue
            member = members.get(name + '.pkl')
            if member is None:
                stats['missing_pose'] += 1; continue
            try:
                start, end = crop_interval(archive.read(member))
            except ValueError:
                stats['bad_interval'] += 1; continue
            span = end - start
            if not MIN_SPAN <= span <= MAX_SPAN:
                stats['span_out_of_range'] += 1; continue
            buckets[str(record.get('signer'))].append(
                dict(sample_id=name, signer=str(record.get('signer')), start=start, end=end, span=span))
        rng = random.Random(SEED); pools = {}
        for signer in sorted(buckets):
            pools[signer] = sorted(buckets[signer], key=lambda r: r['sample_id']); rng.shuffle(pools[signer])
        cursor = {signer: 0 for signer in pools}; selected = []; replaced = []
        while any(cursor[s] < len(pools[s]) for s in pools) and len(selected) < per_signer * len(pools):
            for signer in sorted(pools):
                if sum(r['signer'] == signer for r in selected) >= per_signer:
                    continue
                while cursor[signer] < len(pools[signer]):
                    row = pools[signer][cursor[signer]]; cursor[signer] += 1
                    if not _source_usable(row):
                        replaced.append(dict(sample_id=row['sample_id'], reason='source_shape_fps_or_range')); continue
                    selected.append(row); break
        selected.sort(key=lambda r: r['sample_id'])
        samples = []; references = []; first_frame = None
        for row in selected:
            name = row['sample_id']; source = VIDEOS / f'{name}.mp4'; video = output / 'inputs' / f'{name}.mp4'
            info, first = write_clip(source, video, row['start'], row['end'])
            full = pose_static(archive.read(members[name + '.pkl']))
            if full['pose_frames'] != info['raw_frames'] or (full['start'], full['end']) != (row['start'], row['end']):
                raise ValueError(f'{name}: pose archive and source video disagree')
            samples.append(dict(
                sample_id=name, case_id=name, kind='positive', group='test', signer_id=row['signer'],
                video=str(video), video_sha256=sha(video), source_video=str(source),
                source_video_sha256=sha(source), crop_start=row['start'], crop_end_exclusive=row['end'], **info))
            ref = test[name]
            references.append(dict(sample_id=name, signer=str(ref.get('signer')), gt_gloss=ref['gloss'],
                                   ref_sentence_upstream=ref['text']))
            if first_frame is None:
                first_frame = first
            print(json.dumps(dict(prepared=name, frames=info['frames'], raw_frames=info['raw_frames'])), flush=True)
    save(output / 'eval/references-test.json', references, evaluation=True)
    save(output / 'selection.json', dict(
        rule=f'test_split_seed_{SEED}_shuffle_within_signer_{per_signer}_each_span_{MIN_SPAN}_to_{MAX_SPAN}',
        seed=SEED, per_signer=per_signer, eligible={s: len(v) for s, v in buckets.items()},
        selected=len(selected), replaced=replaced, unmatched=[r['sample_id'] for r in selected
                                                                if r['sample_id'] not in {x['sample_id'] for x in samples}]))
    train_manifest = read(TRAIN / 'manifest.json')
    avatar_manifest = read(AVATAR / 'manifest.json')
    for sample in train_manifest['samples']:
        sample['group'] = 'train'
    for sample in avatar_manifest['samples']:
        sample['group'] = 'avatar'
    save(output / 'manifest.json', dict(
        protocol='rejection_signal_probe_v1', created_at=datetime.now(timezone.utc).isoformat(),
        test_samples=samples, train_samples=train_manifest['samples'], avatar_samples=avatar_manifest['samples'],
        source_manifest_sha256=dict(train=sha(TRAIN / 'manifest.json'), avatar=sha(AVATAR / 'manifest.json')),
        annotation_sha256={s: sha(ANNOTATIONS / f'csl-daily.{s}') for s in ('train', 'dev', 'test')},
        script_sha256=sha(__file__), camera_and_new_signers='NOT_RUN',
        note='Scores are read in a separate process on the same pinned weights; nothing here is a product change.'))
    print(json.dumps(dict(prepared_test=len(samples), eligible={s: len(v) for s, v in buckets.items()}, **stats)), flush=True)


@contextmanager
def capture(runtime, mode):
    """Wrap ``mt5_model.generate`` of this process's model to keep beam/greedy scores.

    The wrapper returns only ``sequences`` to the runtime, so the decoded text is the
    production text.  ``mode='beam'`` asks for the two best hypotheses of the same
    4-beam search (the top one is unchanged); ``mode='greedy'`` is a separate 1-beam
    pass whose per-step distributions belong to the path actually decoded.
    """
    target = runtime._model.mt5_model
    absent = object(); previous = target.__dict__.get('generate', absent); original = target.generate
    box = {}
    def generate(*args, **kwargs):
        extra = dict(output_scores=True, return_dict_in_generate=True)
        if mode == 'beam':
            extra['num_return_sequences'] = 2
        result = original(*args, **kwargs, **extra)
        box['sequences'] = result.sequences.detach().cpu().clone()
        box['scores'] = [s.detach().float().cpu() for s in result.scores]
        box['sequence_scores'] = result.sequences_scores.detach().float().cpu().clone() if mode == 'beam' else None
        return result.sequences
    target.generate = generate
    try:
        yield box
    finally:
        if previous is absent:
            del target.__dict__['generate']
        else:
            target.generate = previous


def features(backend, tokenizer, beam, greedy, length_penalty):
    import torch
    rows = {}
    seq, scores = beam['sequences'], beam['sequence_scores']
    first, second = seq[0].tolist(), seq[1].tolist()
    tokens = [t for t in first[1:] if t not in tokenizer.all_special_ids]
    shared = 0
    for a, b in zip(first[1:], second[1:]):
        if a != b:
            break
        shared += 1
    eos = tokenizer.eos_token_id
    length = (first[1:].index(eos) + 1) if eos in first[1:] else len(first) - 1
    rows.update(beam_score=float(scores[0]), beam_score_second=float(scores[1]),
                beam_margin=float(scores[0] - scores[1]), beam_shared_prefix=shared,
                generated_tokens=len(tokens), generation_steps=len(beam['scores']),
                sum_logprob=float(scores[0]) * length ** length_penalty,
                mean_logprob=float(scores[0]) * length ** (length_penalty - 1))
    if greedy is not None:
        gseq = greedy['sequences'][0].tolist()
        step_logprobs = []
        for step, token in enumerate(gseq[1:len(greedy['scores']) + 1]):
            step_logprobs.append(float(torch.log_softmax(greedy['scores'][step][0], dim=-1)[token]))
        rows.update(greedy_tokens=len(greedy['scores']), greedy_mean_logprob=sum(step_logprobs) / max(1, len(step_logprobs)),
                    greedy_min_logprob=min(step_logprobs) if step_logprobs else None,
                    greedy_text_logprob=sum(step_logprobs))
    return rows


def infer(output):
    import torch  # before onnxruntime, the same import order the service uses
    from slbridge.model_adapters import load_model_adapter
    from slbridge.runtime_options import RuntimeOptions
    from slbridge.uni_sign_preprocess import orient_pose_window
    config = read(BUNDLE / 'manifest.json')
    assert config['run_id'] == 'uni-sign-csl-daily-pose-only-182913ca', config['run_id']
    adapter = load_model_adapter(BUNDLE, options=RuntimeOptions(device='cuda', intra_op_threads=4))
    backend = adapter.recognizer
    info = backend.load_model()
    assert info['runtime']['checkpoint_sha256'] == UNI_SHA
    extractor = backend._extractor.runtime_info
    save(output / 'runtime.json', dict(
        runtime=info['runtime'], pose_providers=extractor.get('pose_estimation_providers'),
        pose_device=extractor.get('pose_device'), bundle_manifest_sha256=sha(BUNDLE / 'manifest.json'),
        script_sha256=sha(__file__), gpu=torch.cuda.get_device_name(0), cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'),
        extra=dict(beam='top-2 of the same 4-beam search', greedy='separate 1-beam pass with per-step log-probs')))
    tokenizer = backend._runtime._tokenizer
    length_penalty = backend._runtime._model.mt5_model.generation_config.length_penalty
    path = output / 'outputs.jsonl'
    done = {json.loads(line)['sample_id'] for line in path.read_text(encoding='utf-8').splitlines()} if path.exists() else set()
    manifest = read(output / 'manifest.json')
    samples = manifest['train_samples'] + manifest['test_samples'] + manifest['avatar_samples']
    for index, sample in enumerate(samples):
        name = sample['sample_id']
        if name in done:
            continue
        video = Path(sample['video']); assert sha(video) == sample['video_sha256']
        if sample.get('frames') and sample['frames'] > backend.max_video_frames:
            row = dict(sample_id=name, group=sample['group'], kind=sample['kind'], signer=sample.get('signer_id'),
                       frames=sample['frames'], text='', skipped='over_backend_frame_limit',
                       limit=backend.max_video_frames)
            with path.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(row, ensure_ascii=False) + '\n')
            continue
        backend._stabilizer.reset()
        started = time.perf_counter()
        pose, metrics, _time_range = backend._video_pose_window(video)
        pose = orient_pose_window(pose, backend.pose_orientation)
        row = dict(sample_id=name, group=sample['group'], kind=sample['kind'], signer=sample.get('signer_id'),
                   frames=sample.get('frames'), valid_body_fraction=pose.quality['valid_body_fraction'],
                   pose_ms=round((time.perf_counter() - started) * 1000, 1))
        if pose.quality['valid_body_fraction'] < .1:
            row.update(text='', refused='insufficient_body_frames')
        else:
            with capture(backend._runtime, 'beam') as beam:
                text, timings = backend._runtime.infer(pose, num_beams=backend.num_beams, max_new_tokens=backend.max_new_tokens)
            with capture(backend._runtime, 'greedy') as greedy:
                greedy_text, _ = backend._runtime.infer(pose, num_beams=1, max_new_tokens=backend.max_new_tokens)
            row.update(text=text.strip(), greedy_text=greedy_text.strip(), refused=None, score_kind=SCORE_KIND,
                       **features(backend, tokenizer, beam, greedy, length_penalty), **timings)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
        if index % 10 == 0:
            print(json.dumps(dict(i=index, id=name, group=sample['group'], text=row.get('text'),
                                  beam_score=row.get('beam_score'), pose_ms=row['pose_ms']), ensure_ascii=False), flush=True)
    print(json.dumps(dict(inferred=sum(1 for _ in path.open(encoding='utf-8')))), flush=True)


def auc(positives, negatives):
    """Probability that a correct sample scores higher than a wrong one (0.5 = no signal)."""
    if not negatives or not positives:
        return None
    wins = ties = 0
    for a in positives:
        for b in negatives:
            wins += a > b; ties += a == b
    return (wins + .5 * ties) / (len(positives) * len(negatives))


FEATURES = ('beam_score', 'mean_logprob', 'greedy_min_logprob', 'greedy_mean_logprob', 'greedy_text_logprob',
            'beam_margin', 'greedy_same')


def evaluate(output):
    import sacrebleu
    from experiments.p1.eval.metrics import normalize_text
    rows = [json.loads(line) for line in (output / 'outputs.jsonl').read_text(encoding='utf-8').splitlines()]
    train_refs = {r['sample_id']: r for r in read(TRAIN / 'eval/references.json')}
    test_refs = {r['sample_id']: r for r in read(output / 'eval/references-test.json')}
    all_train_texts = {normalize_text(r['text']) for r in load_annotations('train').values()}
    for row in rows:
        reference = (train_refs if row['group'] == 'train' else test_refs).get(row['sample_id'])
        row['reference'] = reference['ref_sentence_upstream'] if reference else None
        row['exact'] = (normalize_text(row['text']) == normalize_text(row['reference'])) if reference else None
        row['reference_in_train_split'] = normalize_text(row['reference']) in all_train_texts if reference else None
        row['greedy_same'] = row.get('greedy_text') == row['text'] if 'greedy_text' in row else None
    usable = [r for r in rows if r['text'] and not r.get('skipped')]
    positives = [r for r in usable if r['exact'] is True]
    groups = dict(
        train_wrong=[r for r in usable if r['group'] == 'train' and r['exact'] is False],
        test_wrong=[r for r in usable if r['group'] == 'test' and r['exact'] is False],
        avatar=[r for r in usable if r['group'] == 'avatar' and r['kind'] != 'control'],
        controls=[r for r in usable if r['kind'] == 'control'])
    groups['unseen_or_avatar'] = groups['test_wrong'] + groups['avatar']
    groups['everything_wrong_or_unknown'] = groups['train_wrong'] + groups['unseen_or_avatar'] + groups['controls']
    hyp = {g: [normalize_text(r['text']) for r in rows if r['group'] == g and r['kind'] != 'control' and r['text']]
           for g in ('train', 'test', 'avatar')}
    ref = {g: [normalize_text(r['reference']) for r in rows if r['group'] == g and r['kind'] != 'control' and r['text']]
           for g in ('train', 'test')}
    report = dict(scope='retrospective_proxy_on_this_machine_upload_path_no_camera_no_new_signer',
                  auc_definition='P(correct scores higher than wrong); 0.5 = no signal',
                  groups={}, diagnostics={}, features={},
                  inputs=dict(outputs_sha256=sha(output / 'outputs.jsonl'),
                              references_test_sha256=sha(output / 'eval/references-test.json'),
                              script_sha256=sha(__file__)))
    for g in ('train', 'test', 'avatar'):
        cases = [r for r in usable if r['group'] == g and r['kind'] != 'control']
        entry = dict(n=len(cases), skipped=sum(1 for r in rows if r['group'] == g and r.get('skipped')),
                     nonempty=sum(bool(r['exact'] is not None or True) for r in cases))
        if g in ref and ref[g]:
            entry.update(exact=sum(bool(r['exact']) for r in cases),
                         exact_rate=round(sum(bool(r['exact']) for r in cases) / len(cases), 4),
                         bleu4=round(sacrebleu.corpus_bleu(hyp[g], [ref[g]]).score, 2))
            if g == 'test':
                entry['reference_text_in_train_split'] = sum(bool(r['reference_in_train_split']) for r in cases)
        report['groups'][g] = entry
    pick = ('sample_id', 'text', 'reference', 'beam_score', 'greedy_min_logprob')
    report['diagnostics'] = dict(
        train_wrong=[{k: r.get(k) for k in pick} for r in groups['train_wrong']],
        test_correct=[{k: r.get(k) for k in pick} for r in positives if r['group'] == 'test'],
        controls=[{k: r.get(k) for k in pick + ('greedy_text',)} for r in groups['controls']],
        skipped=[{k: r.get(k) for k in ('sample_id', 'frames', 'limit')} for r in rows if r.get('skipped')])
    for name in FEATURES:
        value = (lambda r: float(r[name])) if name == 'greedy_same' else (lambda r: r[name])
        pos = [value(r) for r in positives if r.get(name) is not None]
        negs = {g: [value(r) for r in rs if r.get(name) is not None] for g, rs in groups.items()}
        entry = dict(positives=len(pos), auc={g: auc(pos, v) for g, v in negs.items()}, operating_points={})
        ordered = sorted(pos)
        for false_reject in (.01, .02, .05):
            if not ordered:
                break
            k = min(max(1, round(false_reject * len(ordered))), len(ordered) - 1)
            threshold = ordered[k]
            flagged = {g: [r['sample_id'] for r in rs if r.get(name) is not None and value(r) < threshold]
                       for g, rs in groups.items()}
            entry['operating_points'][f'false_reject_{int(false_reject * 100)}pct'] = dict(
                threshold=threshold, false_rejected_correct=k, false_rejected_correct_ids=[
                    r['sample_id'] for r in positives if r.get(name) is not None and value(r) < threshold],
                rejected_share={g: round(len(v) / len(negs[g]), 3) if negs[g] else None for g, v in flagged.items()},
                rejected_ids={g: v for g, v in flagged.items() if g in ('train_wrong', 'controls')})
        report['features'][name] = entry
    report['positives'] = dict(total=len(positives), by_group={g: sum(r['group'] == g for r in positives) for g in ('train', 'test')},
                               beam_score_min=min(r['beam_score'] for r in positives),
                               beam_score_lowest=[{k: r.get(k) for k in pick} for r in sorted(positives, key=lambda r: r['beam_score'])[:8]])
    save(output / 'eval/report.json', report, evaluation=True)
    print(json.dumps(dict(groups=report['groups'], positives=report['positives']['by_group'],
                          diagnostics=report['diagnostics']), ensure_ascii=False), flush=True)
    for name, entry in report['features'].items():
        print(json.dumps(dict(feature=name, auc={g: (round(v, 3) if v is not None else None) for g, v in entry['auc'].items()},
                              points={k: (round(v['threshold'], 3), v['false_rejected_correct'], v['rejected_share'])
                                      for k, v in entry['operating_points'].items()}), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['prepare', 'infer', 'evaluate'])
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/rejection-signal-linux-20261124')
    parser.add_argument('--per-signer', type=int, default=20)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'artifacts'):
        parser.error('Use an artifacts output directory')
    output.mkdir(parents=True, exist_ok=True)
    globals()[args.stage](output) if args.stage != 'prepare' else prepare(output, args.per_signer)
