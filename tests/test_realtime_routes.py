from contextlib import contextmanager
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from slbridge import realtime_routes as r
from slbridge.realtime_worker import LiveSession
from tests.test_realtime_protocol import frame


class Service:
    def __init__(self, event_log_dir=None):
        self.sessions=[]
        self.event_log_dir=event_log_dir
    def status(self):return {'enabled':True,'ready':True}
    def create_session(self, start):
        @contextmanager
        def factory(session):
            class Engine:
                info={'model_id':'fixture'}
                def feed(self, value):session.emit('word',gloss='我',status='partial')
                def boundary(self):return 'empty'
                def finish(self):pass
                def cancel(self):pass
            yield Engine()
        s=LiveSession(source_epoch=start['source_epoch'],engine_factory=factory,
                      event_log_dir=self.event_log_dir, sampling_trace=start.get('sampling_trace', False))
        self.sessions.append(s);return s


def client(service=None, token=None):
    app=FastAPI();r.mount_realtime_routes(app,lambda:service,bearer_token=token)
    return TestClient(app)


def start(ws):
    ws.send_json(dict(type='start',protocol='csl-realtime-v1',sign_language='csl',source_epoch=3,fps=30))
    assert ws.receive_json()['type']=='ready'


def test_disabled_route_does_not_advertise_live_inference():
    with client() as c:
        assert c.get('/v3/realtime').json()['enabled'] is False
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect('/v3/realtime'):pass


def test_websocket_checks_token_and_origin_before_starting_a_worker():
    service=Service()
    with client(service,'secret') as c:
        for headers in [{}, {'authorization':'Bearer wrong'},
                        {'authorization':'Bearer secret','origin':'https://hostile.invalid'}]:
            with pytest.raises(WebSocketDisconnect):
                with c.websocket_connect('/v3/realtime',headers=headers):pass
    assert service.sessions==[]


def test_incremental_frame_events_and_natural_finish():
    service=Service()
    with client(service) as c:
        with c.websocket_connect('/v3/realtime',headers={'origin':'http://testserver'}) as ws:
            start(ws);ws.send_json(frame());kinds=[]
            while 'ack' not in kinds:kinds.append(ws.receive_json()['type'])
            assert 'word' in kinds
            ws.send_json({'type':'finish'})
            assert ws.receive_json()['type']=='finished'
    assert service.sessions[0].join(1)


def test_bad_epoch_stops_the_worker_and_never_flushes_a_sentence():
    service=Service()
    with client(service) as c:
        with c.websocket_connect('/v3/realtime') as ws:
            start(ws);ws.send_json(frame(epoch=4))
            assert ws.receive_json()['type']=='error'
    assert service.sessions[0].join(1)


def test_boundary_receipt_survives_immediate_finish_and_follows_the_frame():
    with client(Service()) as c:
        with c.websocket_connect('/v3/realtime') as ws:
            ws.send_json(dict(type='start',protocol=r.PROTOCOL,sign_language='csl',source_epoch=3,fps=30))
            ready = ws.receive_json()
            assert ready['type']=='ready' and ready['capabilities']['boundary_ack'] is True
            ws.send_json(frame())
            ws.send_json(dict(type='boundary',request_id=12))
            ws.send_json(dict(type='finish'))
            events = [ws.receive_json() for _ in range(4)]
    assert [e['type'] for e in events] == ['word','ack','boundary_ack','finished']
    receipt = events[2]
    assert (receipt['request_id'],receipt['status'],receipt['outcome']) == (12,'processed','empty')
    assert receipt['after_frame_index'] == receipt['last_processed_frame'] == 0


@pytest.mark.parametrize('request_value', [True, 0, '4', 2**31])
def test_invalid_boundary_id_is_rejected(request_value):
    with client(Service()) as c:
        with c.websocket_connect('/v3/realtime') as ws:
            start(ws)
            ws.send_json(dict(type='boundary',request_id=request_value))
            assert ws.receive_json()['type']=='error'


def test_advice_jobs_can_be_read_after_the_native_stream_has_finished():
    service=Service();service.assistance_result=lambda job:{'status':'risk','text':'请核对。'} if job=='a'*32 else None
    with client(service) as c:
        assert c.get('/v3/realtime/assistance/'+'a'*32).json()['status']=='risk'
        assert c.get('/v3/realtime/assistance/not-a-job').status_code==404


def test_sampling_trace_captures_wire_decode_and_processed_frame(tmp_path):
    with client(Service(tmp_path)) as c:
        with c.websocket_connect('/v3/realtime') as ws:
            ws.send_json(dict(type='start', protocol=r.PROTOCOL, sign_language='csl',
                              source_epoch=3, fps=30, sampling_trace=True))
            ready = ws.receive_json()
            filename = ready['capabilities']['sampling_trace_file']
            assert not (tmp_path / filename).exists()
            ws.send_json(frame())
            ws.send_json({'type': 'finish'})
            events = [ws.receive_json() for _ in range(3)]
    assert events[-1]['type'] == 'finished'
    assert events[-1]['sampling_trace']['file'] == filename
    rows = [json.loads(line) for line in (tmp_path / filename).read_text().splitlines()]
    assert rows[0]['session_id'] == ready['session_id']
    ingress = next(row for row in rows if row['stage'] == 'frame_ingress')
    assert ingress['frame_index'] == 0 and ingress['jpeg_decode_ms'] >= 0
    ack = next(row for row in rows if row['stage'] == 'frame_processed')
    assert ack['frame_index'] == 0 and ack['queue_ms'] >= 0
    assert rows[-1]['stage'] == 'session_end' and rows[-1]['frames_completed'] == 1
    assert not any({'gloss','text','jpeg'} & row.keys() for row in rows)
