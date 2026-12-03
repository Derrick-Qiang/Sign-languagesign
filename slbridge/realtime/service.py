"""Coordinate one live CSL session with a standalone or shared pose frontend."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import json
import hashlib
import math
from pathlib import Path
import threading
import time

from slbridge.realtime.protocol import PROTOCOL, MAX_MESSAGE_BYTES, MAX_SESSION_SECONDS
from slbridge.realtime.worker import LiveSession
from slbridge.recognition.runtime import RuntimeBusy
from slbridge.slrt.assets import SLRTConfig


@dataclass(frozen=True)
class RealtimeConfig:
    slrt: SLRTConfig
    pause_seconds: float = .8
    max_seconds: float = 8.
    queue_size: int = 16
    llm: dict = field(default_factory=lambda:{'enabled':False})
    translate_without_words: bool = False
    max_pose_frames: int = 256
    adaptive_stride: bool = False
    event_log_dir: str | None = None
    source_sha256: str | None = None
    slrt_source_sha256: str | None = None
    sentence_translation: bool = True

    def __post_init__(self):
        for name, low, high in [('pause_seconds',.4,2),('max_seconds',1,20)]:
            value = getattr(self,name)
            if type(value) not in {int,float} or not math.isfinite(value) or not low <= value <= high:
                raise ValueError('Invalid live '+name)
        if type(self.max_pose_frames) is not int or not 16 <= self.max_pose_frames <= 1024:
            raise ValueError('Invalid live max_pose_frames')
        if type(self.adaptive_stride) is not bool:
            raise ValueError('Invalid live adaptive_stride')
        if type(self.queue_size) is not int or not 1 <= self.queue_size <= 128:
            raise ValueError('Invalid live queue_size')
        if not isinstance(self.llm,dict) or type(self.llm.get('enabled',False)) is not bool:
            raise ValueError('Invalid live LLM configuration')
        if type(self.translate_without_words) is not bool:
            raise ValueError('Invalid live translate_without_words')
        if type(self.sentence_translation) is not bool:
            raise ValueError('Invalid live sentence_translation')
        if not self.sentence_translation and self.slrt.pose_backend != 'rtmpose-experimental':
            raise ValueError('Words-only live recognition requires the RTMPose frontend')
        if self.event_log_dir is not None and (not isinstance(self.event_log_dir,str) or not self.event_log_dir):
            raise ValueError('Invalid live event_log_dir')
        from slbridge.realtime.llm_assistance import LLMConfig
        try:
            LLMConfig(**self.llm)
        except TypeError as error:
            raise ValueError('Unknown LLM configuration field') from error

    @classmethod
    def from_file(cls, path):
        path = Path(path).resolve()
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        allowed = {'schema_version','slrt_config_file','pause_seconds','max_seconds','queue_size','llm',
                   'translate_without_words','max_pose_frames','adaptive_stride','event_log_dir',
                   'sentence_translation'}
        if (not isinstance(data,dict) or set(data)-allowed or type(data.get('schema_version')) is not int
                or data['schema_version'] != 1 or not isinstance(data.get('slrt_config_file'),str)):
            raise ValueError('Invalid realtime server configuration')
        slrt_file = Path(data['slrt_config_file'])
        if not slrt_file.is_absolute():
            slrt_file = path.parent/slrt_file
        values = {k:v for k,v in data.items() if k not in {'schema_version','slrt_config_file'}}
        if 'event_log_dir' in values and values['event_log_dir'] is not None:
            log_dir = values['event_log_dir']
            if not isinstance(log_dir,str) or not log_dir:
                raise ValueError('Invalid live event_log_dir')
            log_dir = Path(log_dir)
            values['event_log_dir'] = str(log_dir if log_dir.is_absolute() else path.parent/log_dir)
        return cls(slrt=SLRTConfig.from_file(slrt_file), source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                   slrt_source_sha256=hashlib.sha256(slrt_file.read_bytes()).hexdigest(), **values)


class UnavailableRealtime:
    def status(self):
        return dict(enabled=True, ready=False, protocol=PROTOCOL, reason='initialization_failed')
    def create_session(self, start, *, max_seconds=None, pose_sink=None):
        raise RuntimeBusy('Live runtime is unavailable')
    def assistance_result(self, job_id):return None
    async def wait_assistance_result(self, job_id, seconds):return None
    def close(self):pass


class RealtimeService:
    def __init__(self, manager, config, *, runtime_factory=None):
        self.manager, self.config = manager, config
        self._runtime_factory = runtime_factory
        self.runtime = None
        self._standalone_frontend = None
        self._expected = None
        self._generation = None
        self._model_id = None
        self._lock = threading.RLock()
        self._active = None
        self._last_performance = None
        self._closed = False
        self.assister = None

    def warmup(self):
        if not self.config.sentence_translation:
            from slbridge.slrt.pose import RTMPoseExperimentalFrontend

            self._standalone_frontend = RTMPoseExperimentalFrontend(self.config.slrt, verify_multiple_people=True)
            self._load_runtime()
            self._prepare_live_worker(self._standalone_frontend.extractor)
        else:
            with self.manager.native_session() as native:
                info = self.manager.describe() or {}
                if (info.get('sign_language') != 'csl' or not callable(getattr(native,'live_pose_extractor',None))
                        or not callable(getattr(native,'translate_pose_arrays',None))):
                    raise ValueError('Live CSL requires the existing Uni-Sign pose backend')
                self._load_runtime()
                self._prepare_live_worker(None)
                self._expected, self._generation = native, self.manager.generation
                self._model_id = info['model_id']
        from slbridge.realtime.llm_assistance import AdviceQueue, LLMConfig
        self.assister = AdviceQueue(LLMConfig(**self.config.llm))

    def _load_runtime(self):
        factory = self._runtime_factory
        if factory is None:
            from slbridge.slrt.runtime import SLRTRuntime

            factory = SLRTRuntime
        self.runtime = factory(self.config.slrt)

    @contextmanager
    def _pose_session(self):
        if self._standalone_frontend is not None:
            extractor = self._standalone_frontend.extractor
            extractor.reset_detection()
            yield extractor, None
            return
        with self.manager.native_session(expected_model=self._expected) as native:
            with native.live_pose_extractor(detect_stride=self.config.slrt.pose_detect_stride) as extractor:
                yield extractor, native.translate_pose_arrays

    def status(self):
        with self._lock:
            translation = self.config.sentence_translation
            if translation:
                ready_source = (self._expected is not None and self.manager.recognizer is self._expected
                                and self.manager.generation == self._generation)
                offline_busy = self.manager.status()['state'] == 'inferencing'
            else:
                ready_source = self._standalone_frontend is not None
                offline_busy = False
            ready = not self._closed and self.runtime is not None and ready_source
            assistance = bool(self.assister and self.assister.enabled)
            return dict(enabled=True, ready=ready, busy=self._active is not None or offline_busy, protocol=PROTOCOL,
                 reason=None if ready else 'model_not_ready_or_changed',
                 pipeline={'id':'slrt-pause-unisign-v1' if translation else 'slrt-live-words-v1',
                           'translation_model_id':self._model_id,
                           'model_generation':self._generation,'slrt_model_id':self.config.slrt.model_id,
                           'realtime_config_sha256':self.config.source_sha256,
                           'slrt_config_sha256':self.config.slrt_source_sha256,
                           'slrt_checkpoint_sha256':self.config.slrt.checkpoint_sha256,
                           'precision':self.config.slrt.precision,'pose_detect_stride':self.config.slrt.pose_detect_stride,
                           'stride':self.config.slrt.stride,'vote_size':self.config.slrt.vote_size,
                           'window_size':self.config.slrt.window_size,
                           'adaptive_stride':self.config.adaptive_stride,
                           'soft_blank_threshold':self.config.slrt.soft_blank_threshold,
                           'translate_without_words':self.config.translate_without_words},
                 input={'image_format':'JPEG','max_width':512,'max_height':512,'capture_fps_range':[10,30],
                        'pose_protocol':'shared_rtmpose133_square320_ref512_v1'},
                 features={'incremental_words':True,'sentence_translation':translation,
                           'word_evidence_review':translation,
                           'sampling_trace':bool(self.config.event_log_dir),
                           'llm_assistance':translation and assistance,
                           'gloss_drafts':not translation and assistance,
                           'native_streaming_translation':False},
                 limits={'queue_frames':self.config.queue_size,'max_message_bytes':MAX_MESSAGE_BYTES,
                         'max_session_seconds':MAX_SESSION_SECONDS,'max_utterance_seconds':self.config.max_seconds},
                 performance={'active':self._active.performance() if self._active is not None else None,
                              'last':self._last_performance})

    def _prepare_live_worker(self, extractor):
        import numpy as np
        started = time.perf_counter()
        try:
            pose = extractor.warmup_live() if callable(getattr(extractor,'warmup_live',None)) else None
            slrt_started = time.perf_counter()
            self.runtime.predict(np.zeros((16,320,320,3),np.uint8),np.zeros((16,133,3),np.float32))
            return dict(total_ms=(time.perf_counter()-started)*1000, pose=pose,
                        slrt_ms=(time.perf_counter()-slrt_started)*1000)
        finally:
            self.runtime.clear_frame_cache()

    def create_practice_session(self, *, fps, max_seconds, pose_sink):
        return self.create_session(dict(source_epoch=0, fps=fps),
                                   max_seconds=max_seconds, pose_sink=pose_sink)

    def create_session(self, start, *, max_seconds=None, pose_sink=None):
        if not 10 <= start['fps'] <= 30:
            raise ValueError('Live capture must be in [10,30] FPS')
        with self._lock:
            if not self.status()['ready'] or self._active is not None:
                raise RuntimeBusy('Live session is busy or model changed')
            # Assemble immutable capabilities before taking the backend lock.
            # A different status route may hold the manager lock while reading
            # native runtime_info; do not take it in the reverse order below.
            status = self.status()
            pipeline = dict(status['pipeline'], source=start.get('source'),
                            gloss_drafts=status['features']['gloss_drafts'], assistance_wait=True)
            @contextmanager
            def engine_factory(session):
                from slbridge.slrt.pose import RTMPoseExperimentalFrontend
                from slbridge.realtime.engine import RealtimeEngine
                from slbridge.realtime.llm_assistance import SessionAdvice
                with self._pose_session() as (extractor, translator):
                    preparation = self._prepare_live_worker(extractor)
                    frontend = RTMPoseExperimentalFrontend.from_shared(self.config.slrt, extractor)
                    try:
                        engine = RealtimeEngine(session, self.runtime, frontend, self.config.slrt,
                             translator=translator, fps=start['fps'],
                             pause_seconds=self.config.pause_seconds,
                             max_seconds=self.config.max_seconds if max_seconds is None else max_seconds,
                             max_pose_frames=self.config.max_pose_frames,
                             adaptive_stride=self.config.adaptive_stride,
                             translate_without_words=self.config.translate_without_words,
                             pose_sink=pose_sink,
                             assister=(SessionAdvice(self.assister, session)
                                       if self.assister and start.get('assistance', False)
                                       and (translator is not None or self.assister.enabled) else None),
                             model_info=pipeline)
                    except Exception:
                        frontend.close()
                        raise
                    engine.info['preparation'] = preparation
                    try:
                        yield engine
                    finally:
                        engine.close()
                        self.runtime.clear_frame_cache()
            session = LiveSession(source_epoch=start['source_epoch'], engine_factory=engine_factory,
                                  queue_size=self.config.queue_size, on_done=self._release,
                                  event_log_dir=self.config.event_log_dir,
                                  sampling_trace=start.get('sampling_trace',False))
            if session.sampling_trace is not None:
                session.sampling_trace.record('session_requested', fps=start['fps'],
                                              queue_frames=self.config.queue_size,
                                              assistance_requested=start.get('assistance', False),
                                              pause_seconds=self.config.pause_seconds)
            self._active = session
            return session

    def _release(self, session):
        with self._lock:
            if self._active is session:
                self._last_performance = session.performance()
                self._active = None

    def reload_llm(self, llm, *, source_sha256=None):
        from dataclasses import replace
        from slbridge.realtime.llm_assistance import AdviceQueue, LLMConfig
        with self._lock:
            if self._active is not None:
                raise RuntimeBusy('Live session is active; apply after it ends')
            config = replace(self.config, llm=dict(llm),
                             source_sha256=source_sha256 or self.config.source_sha256)
            assister = AdviceQueue(LLMConfig(**config.llm))
            previous = self.assister
            if previous is not None and not previous.close():
                assister.close()
                raise RuntimeBusy('Previous advice worker did not stop')
            self.assister, self.config = assister, config
        return self.status()

    def assistance_result(self, job_id):
        return self.assister.get(job_id) if self.assister else None

    async def wait_assistance_result(self, job_id, seconds):
        assister = self.assister
        return await assister.wait_result(job_id, seconds) if assister else None

    def close(self):
        self._closed = True
        with self._lock:
            active = self._active
        if active is not None:
            active.cancel('server_shutdown')
            if not active.join(30):
                raise RuntimeBusy('Native work still owns the live model; do not release it')
            self._release(active)
        if self.runtime is not None:
            self.runtime.close()
            self.runtime = None
        if self._standalone_frontend is not None:
            self._standalone_frontend.close()
            self._standalone_frontend = None
        if self.assister is not None:
            if not self.assister.close():
                raise RuntimeBusy('Advice worker did not stop within its cancellation budget')
