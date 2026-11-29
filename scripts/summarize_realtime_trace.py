"""Read browser and recognition-service sampling logs for the same live session."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from math import ceil
from pathlib import Path


SCHEMA = 'csl-sampling-trace-v1'


def by_stage(rows):
    result = defaultdict(list)
    for row in rows:
        result[row['stage']].append(row)
    return result


def frame_ids(rows):
    return {row['frame_index'] for row in rows}


def timing(rows, key):
    values = sorted(row[key] for row in rows if isinstance(row.get(key), (int, float)))
    return {
        'samples': len(values),
        'p95_ms': round(values[ceil(len(values)*.95)-1], 3) if values else None,
    }


def summarize(browser, server=None):
    if browser.get('schema') != SCHEMA or browser.get('source') != 'browser':
        raise ValueError('Expected a browser sampling export')
    rows = by_stage(browser['records'])
    attempts = rows['capture_attempt']
    captured = frame_ids(attempts)
    last_capture = max(captured, default=-1)
    missing_waits = {
        (row['frame_index'], row['reason']) for row in rows['slot_wait']
        if row['frame_index'] < last_capture and row['frame_index'] not in captured
    }
    same_presentation = sum(
        old.get('presented_frames') is not None and old['presented_frames'] == new.get('presented_frames')
        for old, new in zip(attempts, attempts[1:])
    )
    pending_drafts = {row['job_id']: row['browser_ms'] for row in rows['assistance_pending']}
    draft_results = rows['assistance_result']
    draft_intervals = [(pending_drafts[row['job_id']], row['browser_ms']) for row in draft_results
                       if row.get('job_id') in pending_drafts]
    acks_during_drafts = [row for row in rows['frame_ack']
                         if any(start <= row.get('browser_ms', -1) <= end for start, end in draft_intervals)]
    result = {
        'session_id': browser['session_id'],
        'source_epoch': browser['source_epoch'],
        'browser': {
            'omitted_records': browser['omitted_records'],
            'captured_frames': len(captured),
            'skipped_slots': sum(row['skipped_slots'] for row in attempts),
            'wait_reasons_for_uncaptured_slots': Counter(reason for _, reason in missing_waits),
            'consecutive_captures_with_same_presentation': same_presentation,
            'frame_encode': timing(rows['frame_encoded'], 'encode_ms'),
            'websocket_roundtrip': timing(rows['frame_ack'], 'roundtrip_ms'),
            'send_drop_reasons': Counter(row['reason'] for row in rows['send_drop']),
            'assistance': {
                'announced': len(pending_drafts),
                'result_statuses': Counter(row['status'] for row in draft_results),
                'result_reasons': Counter(row['reason'] for row in draft_results if row.get('reason')),
                'requests': sum(row.get('requests', 0) for row in draft_results),
                'delivery': timing(draft_results, 'elapsed_ms'),
                'queue_wait': timing(draft_results, 'queue_wait_ms'),
                'provider': timing(draft_results, 'latency_ms'),
                'frame_roundtrip_while_waiting': timing(acks_during_drafts, 'roundtrip_ms'),
            },
        },
    }
    if server is None:
        return result

    header, events = server
    if header.get('schema') != SCHEMA or header.get('stage') != 'trace_header':
        raise ValueError('Expected a recognition-service sampling trace')
    if not browser['session_id'] or any(browser[key] != header[key] for key in ('session_id','source_epoch')):
        raise ValueError('Browser and server logs come from different sessions')
    if header['records'] != len(events):
        raise ValueError('Server trace is incomplete')
    native = by_stage(events)
    dropped = defaultdict(list)
    for row in native['frame_drop']:
        dropped[row['reason']].append(row['frame_index'])
    result['server'] = {
        'omitted_records': header['omitted_records'],
        'ingress_frames': len(native['frame_ingress']),
        'processed_frames': len(native['frame_processed']),
        'drop_indices_by_reason': dict(dropped),
        'pose_rejected_indices': [row['frame_index'] for row in native['pose'] if row['status']=='rejected'],
        'slrt_windows': len(native['slrt_window']),
        'slrt_eof_windows': sum(row['eos_padding'] for row in native['slrt_window']),
        'word_segment_reasons': Counter(row['reason'] for row in native['word_segment']),
        'assistance_events': len(native['assistance']),
        'translation_input_frame_indices': [row['frame_indices'] for row in native['translation_input']],
        'jpeg_decode': timing(native['frame_ingress'], 'jpeg_decode_ms'),
        'frame_queue': timing(native['frame_started'], 'queue_ms'),
        'pose_extraction': timing(native['pose'], 'pose_ms'),
    }
    # An unretained or still-running log cannot show which unmatched frames are missing.
    if browser['omitted_records'] or header['omitted_records'] or not rows['ws_end'] or not native['session_end']:
        result['alignment'] = {'status': 'partial_trace'}
        return result
    sent = frame_ids(rows['frame_sent'])
    ingress = frame_ids(native['frame_ingress'])
    processed = frame_ids(native['frame_processed'])
    rejected = {row['frame_index'] for row in native['frame_rejected'] if row['frame_index'] is not None}
    result['alignment'] = {
        'status': 'complete_trace',
        'wire_rejected_indices': sorted(rejected),
        'sent_without_ingress_record': sorted(sent - ingress - rejected),
        'processed_without_browser_ack': sorted(processed - frame_ids(rows['frame_ack'])),
    }
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--browser', type=Path, required=True)
    parser.add_argument('--server', type=Path)
    args = parser.parse_args()
    try:
        browser = json.loads(args.browser.read_text(encoding='utf-8'))
        server = None
        if args.server:
            with args.server.open(encoding='utf-8') as handle:
                header, *rows = (json.loads(line) for line in handle)
            server = (header, rows)
        print(json.dumps(summarize(browser, server), ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError, TypeError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
