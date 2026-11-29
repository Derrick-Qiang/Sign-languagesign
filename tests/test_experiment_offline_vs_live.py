"""A/B/C pairing helpers: metric degradation, verdict states, GT guard."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import experiment_offline_vs_live_abc as abc


def _live_record(sample_id, clip_text, live_text, ref='谢谢！', gloss='谢谢',
                 dropped=0, discontinuity=0):
    return dict(sample_id=sample_id, signer_id='4', ref_sentence_upstream=ref, gt_gloss=gloss,
                clip=dict(text=clip_text, request_status='ok'),
                live=dict(text=live_text, request_status='ok', predicted_gloss=[gloss],
                          summary=dict(frames_processed=30, dropped_input_frames=dropped,
                                       quality_rejected_frames=0, window_count=16, blank_windows=8,
                                       windows_processed=16, current_stride=4, max_stride=4,
                                       translation_rejected=0)))


def test_pair_records_joins_baseline_and_live_by_sample_id():
    rows = abc.pair_records([_live_record('S1', '谢谢！', '谢谢！')], 'clip')
    assert rows[0]['sample_id'] == 'S1'
    assert rows[0]['baseline_text'] == '谢谢！'
    assert rows[0]['live_text'] == '谢谢！'
    assert rows[0]['live_summary']['window_count'] == 16


def test_pair_records_keeps_raw_baseline_when_requested():
    record = _live_record('S1', '谢谢！', '谢谢！')
    record['raw'] = dict(text='谢谢。', request_status='ok')
    rows = abc.pair_records([record], 'raw')
    assert rows[0]['baseline_text'] == '谢谢。'


def test_text_metrics_degrades_without_sacrebleu(monkeypatch):
    from experiments.p1.eval import metrics as m
    monkeypatch.setattr(m, 'corpus_metrics_cslt',
                        lambda *a, **k: (_ for _ in ()).throw(ModuleNotFoundError('sacrebleu')))
    payload = abc.text_metrics([('谢谢！', '谢谢！')])
    assert payload['n'] == 1
    assert payload['mean_char_edit_similarity'] == 1.0
    assert payload['exact_match_count'] == 1
    assert 'bleu_unavailable' in payload


def _summary(edit, identical, n=100, discontinuity=0, dropped=0):
    return dict(n=n,
                metrics=dict(live_vs_clip=dict(mean_char_edit_similarity=edit,
                                               exact_match_count=identical)),
                link=dict(events=dict(input_discontinuity_resets=discontinuity),
                          summary=dict(total_dropped_input_frames=dropped)))


def test_verdict_is_link_neutral_without_discontinuity():
    result = abc.verdict(_summary(0.998, 98))
    assert result['state'] == 'link_neutral'
    assert 'C 组' in result['next_step']


def test_verdict_is_link_degraded_when_discontinuity_resets_exist():
    result = abc.verdict(_summary(0.999, 99, discontinuity=3))
    assert result['state'] == 'link_degraded'
    assert 'input_discontinuity=3' in result['reason']


def test_verdict_is_link_degraded_when_dropped_frames_exist():
    result = abc.verdict(_summary(0.999, 99, dropped=12))
    assert result['state'] == 'link_degraded'
    assert 'dropped_frames=12' in result['reason']


def test_verdict_is_inconclusive_on_moderate_divergence():
    result = abc.verdict(_summary(0.965, 90))
    assert result['state'] == 'inconclusive'


def test_verdict_prefers_link_degraded_below_threshold():
    result = abc.verdict(_summary(0.900, 50))
    assert result['state'] == 'link_degraded'


def test_manifest_guard_rejects_ground_truth_keys(tmp_path):
    with pytest.raises(Exception) as error:
        abc.save(tmp_path / 'manifest.json', dict(ref_sentence_upstream='谢谢！'))
    assert 'ground-truth' in str(error.value).lower()


def test_evaluation_view_allows_ground_truth_keys(tmp_path):
    abc.save(tmp_path / 'eval/records.json', dict(gt_gloss='谢谢'), evaluation=True)
    assert (tmp_path / 'eval/records.json').exists()


def test_event_diagnostics_counts_discontinuity(tmp_path):
    (tmp_path / 'a.json').write_text(__import__('json').dumps(dict(
        error=None, events=[dict(type='utterance_reset', reason='input_discontinuity'),
                            dict(type='utterance_reset', reason='pose_quality')])))
    row = abc._event_diagnostics(tmp_path)
    assert row['input_discontinuity_resets'] == 1
    assert row['utterance_reset_reasons'] == {'input_discontinuity': 1, 'pose_quality': 1}


def test_summary_diagnostics_reports_blank_ratio_and_drops():
    rows = abc.pair_records([_live_record('S1', '谢谢！', '谢谢！', dropped=2),
                             _live_record('S2', '谢谢！', '谢谢！')], 'clip')
    row = abc._summary_diagnostics(rows)
    assert row['total_dropped_input_frames'] == 2
    assert row['samples_with_dropped_input_frames'] == 1
    assert row['blank_window_ratio'] == 0.5


def test_camera_row_reads_reset_reasons_from_sibling_jsonl(tmp_path):
    session = tmp_path / 'abc123'
    session.mkdir()
    (session / 'realtime-status.json').write_text(__import__('json').dumps(dict(
        response=dict(performance=dict(last=dict(native=dict(
            frames_processed=792, dropped_input_frames=0, quality_rejected_frames=0,
            windows_processed=43, window_count=193, blank_windows=192,
            current_stride=4, max_stride=4)))))))
    (session / 'live-abc123.jsonl').write_text('\n'.join([
        __import__('json').dumps(dict(session_id='abc123', type='utterance_reset', reason='utterance_limit')),
        __import__('json').dumps(dict(session_id='abc123', type='utterance_reset', reason='manual_empty')),
        __import__('json').dumps(dict(session_id='other', type='utterance_reset', reason='input_discontinuity')),
    ]))
    row = abc._camera_row(session / 'realtime-status.json')
    assert row['session_id'] == 'abc123'
    assert row['utterance_reset_reasons'] == {'manual_empty': 1, 'utterance_limit': 1}

    assert row['manual_boundary'] is True
    assert row['blank_window_ratio'] == 0.9948


def test_camera_row_reports_input_discontinuity_as_its_own_reason(tmp_path):
    session = tmp_path / 'sid'
    session.mkdir()
    (session / 'realtime-status.json').write_text(__import__('json').dumps(dict(
        response=dict(performance=dict(last=dict(native=dict(
            frames_processed=10, dropped_input_frames=2, window_count=4, blank_windows=0)))))))
    (session / 'live.jsonl').write_text(__import__('json').dumps(
        dict(session_id='sid', type='utterance_reset', reason='input_discontinuity')))
    row = abc._camera_row(session / 'realtime-status.json')
    assert row['utterance_reset_reasons'] == {'input_discontinuity': 1}
    assert row['dropped_input_frames'] == 2


def test_template_payload_is_ground_truth_free():
    from experiments.p1.gt_guard import assert_gt_clean
    payload = abc.template_payload()
    assert_gt_clean(payload)
    assert payload['paired_video']['sample_id'] is None
    assert payload['manual_boundary_enabled'] is None