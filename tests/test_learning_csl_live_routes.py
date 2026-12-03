import asyncio
from contextlib import contextmanager
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
import pytest
from starlette.websockets import WebSocketDisconnect

from slbridge.realtime.protocol import PROTOCOL
from slbridge.realtime.routes import mount_realtime_routes
from slbridge.realtime.service import UnavailableRealtime
from slbridge.realtime.worker import LiveSession
from tests.test_realtime_protocol import frame


PRACTICE_PATH = '/local/practice/csl/live'


class Service:
    def __init__(self):
        self.practice_limits = []

    def create_session(self, start, *, pose_sink=None, max_seconds=None):
        if pose_sink is not None:
            self.practice_limits.append(max_seconds)

        @contextmanager
        def engine_factory(session):
            class Engine:
                info = {'slrt_model_id': 'fixture'}

                def feed(self, decoded):
                    if pose_sink is not None:
                        packet = decoded.packet
                        points = None
                        if packet.frame_index == 0:
                            points = np.zeros((133, 3), dtype=np.float32)
                            points[91] = [128, 384, 0.75]
                            points[92] = [-2, 384, 0.75]
                            points[112] = [256, 128, 0.5]
                            points[0] = [256, 192, 1]
                        pose_sink(packet, points)

                def finish(self):
                    session.emit('word_segment', glosses=['我'], word_evidence=[{
                        'gloss': '我', 'time_range': [0.07, 0.07], 'score': 0.75,
                    }], interrupted=False)

                def cancel(self):
                    pass

            yield Engine()

        return LiveSession(source_epoch=start['source_epoch'], engine_factory=engine_factory)


def connect_and_finish(client, hostname, path):
    with client.websocket_connect(path, headers={'origin': f'http://{hostname}'}) as socket:
        socket.send_json(dict(type='start', protocol=PROTOCOL, sign_language='csl', source_epoch=3, fps=12))
        ready = socket.receive_json()
        assert ready['type'] == 'ready'
        socket.send_json(frame(index=0, timestamp=.071234567))
        socket.send_json(frame(index=1, timestamp=.159876543))
        socket.send_json({'type': 'finish'})
        events = []
        while not events or events[-1]['type'] not in {'error', 'finished'}:
            events.append(socket.receive_json())
    return ready, events


def test_course_route_streams_pose_and_drains_last_words_without_touching_the_normal_route():
    service = Service()
    app = FastAPI()
    mount_realtime_routes(app, lambda: service, practice_path=PRACTICE_PATH, practice_max_seconds=15)
    with TestClient(app) as client:
        ready, events = connect_and_finish(client, 'testserver', PRACTICE_PATH)
        generic, generic_events = connect_and_finish(client, 'testserver', '/v3/realtime')

    assert service.practice_limits == [15]
    assert ready['capabilities']['pose_layout'] == 'coco-wholebody-slrt-63'
    assert [event['type'] for event in events] == ['pose', 'ack', 'pose', 'ack', 'word_segment', 'finished']
    assert [event['sequence'] for event in events] == list(range(1, 7))
    assert all(event['session_id'] == ready['session_id'] and event['source_epoch'] == 3 for event in events)
    first, second = events[0], events[2]
    assert first['time'] == .071234567 and first['frame_index'] == 0
    assert len(first['points']) == 63
    assert first['points'][0] == [0.25, 0.75, 0.75]
    assert first['points'][1] is None
    assert first['points'][21] == [0.5, 0.25, 0.5]
    assert first['points'][52] == [0.5, 0.375, 1.0]
    assert second['time'] == .159876543 and second['frame_index'] == 1 and second['points'] is None
    assert events[-2]['glosses'] == ['我']
    assert 'pose_layout' not in generic['capabilities']
    assert [event['type'] for event in generic_events] == ['ack', 'ack', 'word_segment', 'finished']


def test_course_socket_mount_is_opt_in_and_still_checks_origin():
    default_app = FastAPI()
    mount_realtime_routes(default_app, lambda: Service())
    with TestClient(default_app) as client, pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(PRACTICE_PATH):
            pytest.fail('The normal product socket should not advertise practice pose')

    course_app = FastAPI()
    mount_realtime_routes(course_app, lambda: Service(), practice_path=PRACTICE_PATH)
    with TestClient(course_app) as client, pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(PRACTICE_PATH, headers={'origin': 'https://foreign.invalid'}):
            pytest.fail('A cross-origin connection should not start a camera inference session')


def test_unavailable_course_runtime_reports_the_protocol_error():
    app = FastAPI()
    service = UnavailableRealtime()
    mount_realtime_routes(app, lambda: service, practice_path=PRACTICE_PATH)
    with TestClient(app) as client, client.websocket_connect(PRACTICE_PATH, headers={'origin': 'http://testserver'}) as socket:
        socket.send_json(dict(type='start', protocol=PROTOCOL, sign_language='csl', source_epoch=1, fps=16))
        event = socket.receive_json()
    assert event['type'] == 'error'
    assert event['code'] == 'runtime_busy'


def test_learning_service_uses_the_manifest_queue_for_camera_frames(tmp_path, monkeypatch):
    from prototypes.learning.serve import prepare_csl_live
    from slbridge import realtime_service

    manifest = tmp_path / 'slrt.json'
    manifest.write_text('{"pose_backend": "rtmpose-experimental", "queue_size": 24}')

    class WarmRuntime:
        def __init__(self, manager, config):
            self.config = config

        def warmup(self):
            pass

    monkeypatch.setattr(realtime_service, 'RealtimeService', WarmRuntime)
    service = asyncio.run(prepare_csl_live(SimpleNamespace(csl_live_manifest=manifest)))

    assert service.config.queue_size == service.config.slrt.queue_size == 24
