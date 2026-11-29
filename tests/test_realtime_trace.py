import pytest

from scripts.summarize_realtime_trace import summarize
from slbridge.realtime_trace import TRACE_SCHEMA


def sample_pair():
    identity = dict(schema=TRACE_SCHEMA, session_id='sample', source_epoch=3, omitted_records=0)
    browser = dict(identity, source='browser', records=[
        dict(stage='capture_attempt', frame_index=0, skipped_slots=0, presented_frames=7),
        dict(stage='slot_wait', frame_index=1, reason='encoder_busy'),
        dict(stage='slot_wait', frame_index=2, reason='encoder_busy'),
        dict(stage='capture_attempt', frame_index=2, skipped_slots=1, presented_frames=7),
        dict(stage='frame_sent', frame_index=0),
        dict(stage='frame_sent', frame_index=2),
        dict(stage='frame_sent', frame_index=3),
        dict(stage='ws_end', status='client_stopped'),
    ])
    events = [
        dict(stage='frame_ingress', frame_index=0),
        dict(stage='frame_ingress', frame_index=2),
        dict(stage='frame_rejected', frame_index=3, reason='invalid_wire_frame'),
        dict(stage='frame_drop', frame_index=0, reason='queue_evicted'),
        dict(stage='pose', frame_index=2, status='rejected', pose_ms=10),
        dict(stage='frame_processed', frame_index=2, queue_ms=12),
        dict(stage='session_end', status='stopped'),
    ]
    header = dict(identity, stage='trace_header', records=len(events))
    return browser, (header, events)


def test_summary_separates_capture_wait_queue_drop_pose_and_ack():
    browser, server = sample_pair()
    result = summarize(browser, server)
    assert result['browser']['skipped_slots'] == 1
    assert result['browser']['wait_reasons_for_uncaptured_slots'] == {'encoder_busy': 1}
    assert result['browser']['consecutive_captures_with_same_presentation'] == 1
    assert result['server']['drop_indices_by_reason'] == {'queue_evicted': [0]}
    assert result['server']['pose_rejected_indices'] == [2]
    assert result['alignment'] == dict(status='complete_trace', wire_rejected_indices=[3],
                                       sent_without_ingress_record=[], processed_without_browser_ack=[2])


def test_truncated_or_wrong_session_logs_are_not_used_for_missing_frame_claims():
    browser, server = sample_pair()
    browser['omitted_records'] = 20
    assert summarize(browser, server)['alignment'] == {'status': 'partial_trace'}
    browser['source_epoch'] = 4
    with pytest.raises(ValueError, match='different sessions'):
        summarize(browser, server)


def test_summary_counts_draft_delivery_and_frame_acknowledgments_during_its_wait():
    browser, server = sample_pair()
    browser['records'].extend([
        dict(stage='assistance_pending', browser_ms=100, job_id='job'),
        dict(stage='frame_ack', browser_ms=50, roundtrip_ms=80, frame_index=0),
        dict(stage='frame_ack', browser_ms=500, roundtrip_ms=20, frame_index=2),
        dict(stage='assistance_result', browser_ms=810, job_id='job', status='draft',
             elapsed_ms=710, queue_wait_ms=100, latency_ms=600, requests=1),
    ])
    result = summarize(browser, server)['browser']['assistance']
    assert result['announced'] == result['requests'] == 1
    assert result['result_statuses'] == {'draft': 1}
    assert result['frame_roundtrip_while_waiting'] == {'samples': 1, 'p95_ms':20}
    assert result['queue_wait']['p95_ms'] == 100 and result['provider']['p95_ms'] == 600
