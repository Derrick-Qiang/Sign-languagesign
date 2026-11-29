from contextlib import contextmanager
import json
import threading
import time

import numpy as np

from slbridge import realtime_worker as w
from slbridge.realtime_protocol import DecodedFrame
from slbridge.sources import FramePacket


def packet(index):
    return DecodedFrame(FramePacket(np.zeros((32,32,3),np.uint8),index/30,index,'test'),100+index)


def wait(predicate):
    deadline=time.monotonic()+3
    while not predicate():
        assert time.monotonic()<deadline
        time.sleep(.005)


class Engine:
    info={'model_id':'fixture'}
    def __init__(self, session, gate=None):
        self.session=session;self.gate=gate;self.finished=False;self.closed=False;self.seen=[];self.strides=[]
    def adapt_stride(self, value): self.strides.append(value)
    def feed(self, frame):
        self.seen.append(frame.packet.frame_index)
        if self.gate:self.gate.wait(2)
        self.session.emit('word',status='partial',gloss='A')
    def finish(self):self.finished=True;self.session.emit('sentence',text='A')
    def cancel(self):pass


def session(gate=None, **kwargs):
    engines=[]
    @contextmanager
    def factory(s):
        e=Engine(s,gate);engines.append(e)
        try:yield e
        finally:e.closed=True
    s=w.LiveSession(source_epoch=2,engine_factory=factory,**kwargs)
    s.start();wait(lambda:bool(engines))
    return s,engines


def test_finish_drains_received_frames_and_flushes_only_at_natural_end():
    s,engines=session();s.submit(packet(0));s.submit(packet(1));s.finish()
    assert s.join(2)
    events=s.poll()
    assert engines[0].seen==[0,1] and engines[0].finished and engines[0].closed
    assert engines[0].strides
    assert any(e['type']=='sentence' for e in events)
    assert events[-1]['type']=='finished'
    assert all(e['source_epoch']==2 and e['session_id']==s.session_id for e in events)


def test_cancel_discards_late_native_output_without_closing_running_engine():
    gate=threading.Event();s,engines=session(gate)
    s.poll();s.submit(packet(0));wait(lambda:engines[0].seen)
    s.cancel('changed_source')
    assert not s.join(.01) and not engines[0].closed
    gate.set();assert s.join(2)
    assert not engines[0].finished and engines[0].closed
    assert not any(e['type'] in {'word','sentence','ack'} for e in s.poll())


def test_backpressure_drops_the_oldest_frame_and_keeps_the_session_running():
    gate=threading.Event();s,engines=session(gate,queue_size=1)
    s.poll();s.submit(packet(0));wait(lambda:engines[0].seen)
    assert s.submit(packet(1))
    assert s.submit(packet(2))
    assert s.input_dropped==1 and s.pending_frames==1
    gate.set();s.finish();assert s.join(2)
    events=s.poll()
    assert not any(e['type']=='error' for e in events)
    assert engines[0].seen==[0,2] and engines[0].finished
    assert s.performance()['input_dropped']==1


def test_manual_boundary_is_ordered_between_received_frames():
    s,engines=session();engines[0].boundary=lambda:engines[0].seen.append('boundary')
    s.submit(packet(0));assert s.boundary();s.submit(packet(1));s.finish()
    assert s.join(2)
    assert engines[0].seen==[0,'boundary',1]

def test_session_event_log_records_reported_events_but_not_per_frame_acks(tmp_path):
    s,engines=session(event_log_dir=tmp_path)
    s.submit(packet(0));s.finish();assert s.join(2)
    path=tmp_path/f'live-{s.session_id}.jsonl'
    rows=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    types={row['type'] for row in rows}
    assert {'ready','word','sentence','finished'}<=types
    assert 'ack' not in types
    assert all(row['session_id']==s.session_id for row in rows)
    assert list(tmp_path.glob('sampling-*')) == []


def test_unwritable_event_log_does_not_break_the_session(tmp_path):
    blocked=tmp_path/'blocked';blocked.write_text('not a directory')
    s,engines=session(event_log_dir=blocked,sampling_trace=True)
    s.submit(packet(0));s.finish();assert s.join(2)
    events = s.poll()
    assert any(e['type']=='sentence' for e in events)
    assert events[-1]['type'] == 'finished'
    assert events[-1]['sampling_trace']['status'] == 'write_failed'


def test_full_frame_queue_preserves_boundary_and_its_prefix():
    gate = threading.Event()
    s, engines = session(gate,queue_size=2)
    engines[0].boundary = lambda: engines[0].seen.append('boundary')
    try:
        assert s.submit(packet(0))
        wait(lambda: engines[0].seen)
        for index in (1,2):
            assert s.submit(packet(index))
        assert s.pending_frames == 2
        assert s.boundary(1)
        for index in (3,4,5):
            assert s.submit(packet(index))
        assert s.boundary(1)  # Retrying while pending must not split again.
        assert s.pending_frames == 2 and s.input_dropped == 3
        s.finish()
    finally:
        gate.set()
    assert s.join(2)
    assert engines[0].seen == [0,1,2,'boundary']
    events = s.poll()
    receipts = [e for e in events if e['type']=='boundary_ack']
    assert len(receipts)==1 and receipts[0]['request_id']==1
    assert receipts[0]['after_frame_index'] == receipts[0]['last_processed_frame'] == 2
    assert events[-1]['type']=='finished'


def test_saturation_discards_only_frames_after_the_boundary():
    gate = threading.Event()
    s, engines = session(gate,queue_size=2)
    engines[0].boundary = lambda: engines[0].seen.append('boundary')
    try:
        s.submit(packet(0))
        wait(lambda: engines[0].seen)
        assert s.boundary(1)
        for index in (1,2,3):
            assert s.submit(packet(index))
        assert s.input_dropped == 1 and s.pending_frames == 2
        s.finish()
    finally:
        gate.set()
    assert s.join(2)
    assert engines[0].seen == [0,'boundary',2,3]


def test_boundary_receipt_can_be_replayed_without_repeating_the_operation():
    s, engines = session(queue_size=2)
    engines[0].boundary = lambda: engines[0].seen.append('boundary') or 'empty'
    assert s.boundary(1)
    first = []
    wait(lambda: first.extend(s.poll()) or any(e['type']=='boundary_ack' for e in first))
    assert s.boundary(1)
    s.finish()
    assert s.join(2)
    assert engines[0].seen == ['boundary']
    replayed = next(e for e in s.poll() if e['type']=='boundary_ack')
    original = next(e for e in first if e['type']=='boundary_ack')
    assert replayed['sequence'] > original['sequence']
    assert replayed['request_id'] == original['request_id'] == 1
    assert replayed['outcome'] == original['outcome'] == 'empty'


def test_boundary_backlog_reports_rejection_without_evicting_accepted_controls():
    gate = threading.Event()
    s, engines = session(gate, queue_size=1)
    engines[0].boundary = lambda: engines[0].seen.append('boundary') or 'empty'
    try:
        assert s.submit(packet(0))
        wait(lambda: engines[0].seen)
        for request_id in range(1, 9):
            assert s.boundary(request_id)
        assert not s.boundary(9)
        s.finish()
    finally:
        gate.set()
    assert s.join(2)
    receipts = {e['request_id']: e['status'] for e in s.poll() if e['type'] == 'boundary_ack'}
    assert receipts == {**dict.fromkeys(range(1, 9), 'processed'), 9: 'rejected'}
    assert engines[0].seen == [0] + ['boundary'] * 8
    assert s.input_dropped == 0


def test_opt_in_trace_identifies_queue_eviction_and_survives_stop(tmp_path):
    gate = threading.Event()
    s, engines = session(gate, queue_size=1, event_log_dir=tmp_path, sampling_trace=True)
    path = tmp_path / f'sampling-{s.session_id}.jsonl'
    try:
        for index in (0,1,2):
            assert s.submit(packet(index), decode_ms=1)
            if index == 0:
                wait(lambda: engines[0].seen)
        assert not path.exists()
        s.cancel('client_stop')
    finally:
        gate.set()
    assert s.join(2)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert rows[0]['records'] == len(rows)-1 and rows[0]['omitted_records'] == 0
    drops = [(row['frame_index'],row['reason']) for row in rows if row['stage']=='frame_drop']
    assert drops == [(1,'queue_evicted'),(2,'client_stop')]
    assert [row['frame_index'] for row in rows if row['stage'] == 'frame_processed'] == [0]
    assert rows[-1]['reason'] == 'client_stop'
    assert s.poll()[-1]['sampling_trace']['status'] == 'saved'


def test_sampling_trace_buffer_reports_omitted_records(tmp_path):
    from slbridge.realtime_trace import SamplingTrace

    trace = SamplingTrace(tmp_path, session_id='trial', source_epoch=2, limit=2)
    for frame_index in range(3):
        trace.record('frame_ingress', frame_index=frame_index)
    assert trace.write()['status'] == 'saved'
    rows = [json.loads(line) for line in trace.path.read_text().splitlines()]
    assert rows[0]['omitted_records'] == 1
    assert [row['frame_index'] for row in rows[1:]] == [1,2]
