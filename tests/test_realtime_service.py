import json

from fastapi.testclient import TestClient
import pytest

from slbridge import realtime_service as m
from slbridge.api import create_app
from slbridge.runtime import ModelManager, RuntimeBusy
from tests.test_runtime import Model


def config(tmp_path,**changes):
    slrt=tmp_path/'slrt.json';slrt.write_text(json.dumps({'device':'cpu','pose_backend':'rtmpose-experimental'}))
    path=tmp_path/'realtime.json';path.write_text(json.dumps(dict(schema_version=1,slrt_config_file='slrt.json',**changes)))
    return m.RealtimeConfig.from_file(path)


class Runtime:
    info={}
    vocabulary=('<blank>', '我')
    def __init__(self,*args):self.closed=False
    def predict(self,*args):return None
    def clear_frame_cache(self):pass
    def close(self):self.closed=True


def model():
    native=Model('native');native.live_pose_extractor=lambda **kwargs:None
    native.bundle.manifest.sign_language='csl'
    native.translate_pose_arrays=lambda *args,**kwargs:None
    return native


def test_server_config_resolves_slrt_path_and_rejects_unknown_limits(tmp_path):
    c=config(tmp_path);assert c.slrt.device=='cpu' and c.queue_size<=32
    with pytest.raises(ValueError):config(tmp_path,queue_size=10000)
    with pytest.raises(ValueError):config(tmp_path,endpoint='http://not-a-server-config-field')


def test_single_session_reservation_is_busy_even_before_worker_start(tmp_path):
    manager=ModelManager(initial_recognizer=model())
    service=m.RealtimeService(manager,config(tmp_path),runtime_factory=Runtime);service.warmup()
    start=dict(source_epoch=1,fps=30)
    first=service.create_session(start)
    with pytest.raises(RuntimeBusy):service.create_session(start)
    assert service.status()['busy']
    service.close();assert service.runtime is None


def test_model_switch_disables_old_coordinator_without_touching_libras(tmp_path):
    manager=ModelManager(initial_recognizer=model());service=m.RealtimeService(manager,config(tmp_path),runtime_factory=Runtime)
    service.warmup();manager.switch('next',loader=lambda _:model())
    assert not service.status()['ready']
    with pytest.raises(RuntimeBusy):service.create_session(dict(source_epoch=1,fps=30))
    service.close();manager.close()


def test_api_default_advertises_live_as_disabled():
    manager=ModelManager(initial_recognizer=Model('existing'))
    with TestClient(create_app({},manager=manager)) as client:
        response=client.get('/v3/realtime')
        assert response.status_code==200 and response.json()['enabled'] is False


def test_cli_does_not_silently_drop_the_opt_in_live_configuration(tmp_path,monkeypatch):
    import slbridge.api as api
    from slbridge.api_cli import main
    import uvicorn
    catalog=tmp_path/'catalog.json';catalog.write_text(json.dumps({'schema_version':1,'models':{'test':'weights'}}))
    received=[]
    monkeypatch.setattr(api,'create_app',lambda *a,**kw:received.append(kw) or object())
    monkeypatch.setattr(uvicorn,'run',lambda *a,**kw:None)
    path=tmp_path/'live.json'
    assert main(['--catalog',str(catalog),'--realtime-config',str(path)])==0
    assert received[0].get('realtime_config')==path

def test_live_config_opts_into_pose_only_translation_and_resolves_event_log(tmp_path):
    c=config(tmp_path,translate_without_words=True,event_log_dir='live-events')
    assert c.translate_without_words is True
    assert c.event_log_dir==str(tmp_path/'live-events')
    with pytest.raises(ValueError):config(tmp_path,translate_without_words='yes')
    with pytest.raises(ValueError):config(tmp_path,event_log_dir='')


def test_status_advertises_the_pose_only_translation_switch(tmp_path):
    manager=ModelManager(initial_recognizer=model())
    service=m.RealtimeService(manager,config(tmp_path,translate_without_words=True),runtime_factory=Runtime)
    service.warmup()
    assert service.status()['pipeline']['translate_without_words'] is True
    service.close()

def test_live_config_accepts_long_training_utterances_and_rejects_out_of_range(tmp_path):
    c=config(tmp_path,max_seconds=20,max_pose_frames=512)
    assert c.max_seconds==20 and c.max_pose_frames==512
    with pytest.raises(ValueError):config(tmp_path,max_seconds=21)
    with pytest.raises(ValueError):config(tmp_path,max_pose_frames=8)
    with pytest.raises(ValueError):config(tmp_path,max_pose_frames=2048)

def test_live_config_accepts_the_adaptive_stride_switch(tmp_path):
    assert config(tmp_path,adaptive_stride=True).adaptive_stride is True
    with pytest.raises(ValueError):config(tmp_path,adaptive_stride='yes')


def test_words_only_realtime_works_without_an_offline_model(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from slbridge.slrt import pose

    class Frontend:
        info = {}

        def __init__(self, config, *, verify_multiple_people=False):
            self.extractor = SimpleNamespace(reset_detection=lambda: None)

        @classmethod
        def from_shared(cls, config, extractor):
            frontend = cls(config)
            frontend.extractor = extractor
            return frontend

        def close(self):
            pass

    monkeypatch.setattr(pose, 'RTMPoseExperimentalFrontend', Frontend)
    monkeypatch.setenv('WB_PROXY_API_KEY', 'test-key-no-request')
    service = m.RealtimeService(None, config(tmp_path, sentence_translation=False),
                                runtime_factory=Runtime)
    try:
        service.warmup()
        status = service.status()
        assert status['ready'] and status['features']['sentence_translation'] is False
        assert status['pipeline']['translation_model_id'] is None
        session = service.create_session(dict(source_epoch=1, fps=30))
        session.start()
        session.finish()
        assert session.join(3)
        ready = next(event for event in session.poll() if event['type'] == 'ready')
        assert ready['capabilities']['sentence_translation'] is False
    finally:
        service.close()

    with_drafts = m.RealtimeService(None, config(tmp_path, sentence_translation=False, llm={'enabled': True}),
                                    runtime_factory=Runtime)
    try:
        with_drafts.warmup()
        assert with_drafts.status()['features']['gloss_drafts'] is True
        session = with_drafts.create_session(dict(source_epoch=2, fps=30, assistance=True))
        session.start()
        session.finish()
        assert session.join(3)
        ready = next(event for event in session.poll() if event['type'] == 'ready')
        assert ready['capabilities']['gloss_drafts'] is True
    finally:
        with_drafts.close()
