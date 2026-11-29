from types import SimpleNamespace
import numpy as np
import pytest

from slbridge import realtime_engine as m
from slbridge.realtime_protocol import DecodedFrame
from slbridge.runtime_contracts import CancellationToken
from slbridge.slrt.assets import SLRTConfig
from slbridge.sources import FramePacket
from tests.test_realtime_segment import pose


class Runtime:
    vocabulary=('<blank>','我')
    info={'test_double':True}
    def predict(self,*args):
        return np.array([.01,.99],np.float32),dict(preprocess_ms=0,inference_ms=0,window_total_ms=0)


class BlankRuntime(Runtime):
    def predict(self,*args):
        return np.array([1.,0.],np.float32),dict(preprocess_ms=0,inference_ms=0,window_total_ms=0)


class WindowRecordingRuntime(Runtime):
    def __init__(self):
        self.frames = []

    def predict(self, images, keypoints):
        self.frames.append(tuple(int(image[0, 0, 0]) for image in images))
        return super().predict(images, keypoints)


def setup(moving=True, *, runtime=None, translate_without_words=False, adaptive_stride=False,
          config=None, fps=10, sampling_trace=None, sentence_translation=True):
    events=[];translations=[]
    session=SimpleNamespace(session_id='test',source_epoch=3,cancelled=False,cancellation=CancellationToken(),
                            sampling_trace=sampling_trace,
                            emit=lambda kind,**data:events.append(dict(data,type=kind)))
    class Frontend:
        info={'fixture':True}
        def extract(self,image,**kwargs):return pose(min(int(image[0,0,0]),6)*10 if moving else 0)
        def close(self):pass
    def translate(points,scores,**kwargs):
        translations.append((points.copy(),scores.copy()));return '我想睡觉。',{'shared_pose':True}
    engine=m.RealtimeEngine(session,runtime or Runtime(),Frontend(),config or SLRTConfig(stride=2,vote_size=1),
                            translator=translate if sentence_translation else None,fps=fps,pause_seconds=.8,
                            translate_without_words=translate_without_words,
                            adaptive_stride=adaptive_stride)
    return engine,session,events,translations


def feed(engine,index,image_index=None, *, timestamp=None):
    timestamp=index/engine.tracker.fps if timestamp is None else timestamp
    frame=FramePacket(np.full((32,32,3),index if image_index is None else image_index,np.uint8),timestamp,index,'test')
    engine.feed(DecodedFrame(frame,timestamp*1000))


def test_words_only_idle_does_not_call_the_window_model():
    runtime = WindowRecordingRuntime()
    engine, _, events, _ = setup(moving=False, runtime=runtime, fps=30, sentence_translation=False)
    try:
        for i in range(60):
            feed(engine, i)
        engine.finish()
        assert runtime.frames == []
        assert not any(row['type'] in {'word', 'word_segment'} for row in events)
    finally:
        engine.close()


def test_words_only_wake_primes_with_real_frames_but_starts_voting_at_motion():
    runtime = WindowRecordingRuntime()
    engine, _, events, _ = setup(runtime=runtime, fps=30, sentence_translation=False)

    def one_hand(_, *, frame_index, **kwargs):
        points = pose(high=True)
        points[91:112, 0] += max(0, frame_index - 19) * 6
        return points

    engine.stream.frontend.extract = one_hand
    try:
        for i in range(40):
            feed(engine, i)
        assert runtime.frames[0] == tuple(range(13, 29))
        first_word = next(row for row in events if row['type'] == 'word')
        assert first_word['time_range'][0] == pytest.approx(20 / 30)
    finally:
        engine.close()


def test_words_only_wake_does_not_reuse_context_from_before_a_gap():
    runtime = WindowRecordingRuntime()
    engine, _, _, _ = setup(runtime=runtime, fps=30, sentence_translation=False)
    engine.stream.frontend.extract = lambda _, frame_index, **__: pose(max(0, frame_index - 42) * 8, high=True)
    try:
        for i in (*range(22), *range(40, 62)):
            feed(engine, i)
        assert runtime.frames[0] == (40,) * 5 + tuple(range(40, 51))
    finally:
        engine.close()


def test_words_only_wake_starts_at_the_grid_window_covering_the_onset():
    runtime = WindowRecordingRuntime()
    engine, _, events, _ = setup(runtime=runtime, fps=30, sentence_translation=False)
    engine.stream.frontend.extract = lambda _, frame_index, **__: pose(max(0, frame_index - 20) * 6, high=True)
    try:
        for index in range(40):
            feed(engine, index)
        assert runtime.frames[0] == tuple(range(13, 29))
        first = next(row for row in events if row['type'] == 'word')
        assert first['time_range'][0] == pytest.approx(20 / 30)
    finally:
        engine.close()


def test_words_only_returns_to_zero_inference_after_a_natural_pause():
    runtime = WindowRecordingRuntime()
    engine, _, events, _ = setup(runtime=runtime, fps=30, sentence_translation=False)
    engine.stream.frontend.extract = lambda _, frame_index, **__: pose(min(frame_index, 15) * 8)
    try:
        for i in range(80):
            feed(engine, i)
        assert any(row['type'] == 'word_segment' and row['reason'] == 'pause' for row in events)
        before = len(runtime.frames)
        for i in range(80, 110):
            feed(engine, i)
        assert len(runtime.frames) == before
    finally:
        engine.close()


def test_words_arrive_before_sentence_and_pose_is_reused_at_boundary():
    engine,session,events,translations=setup()
    for i in range(25):feed(engine,i)
    engine.finish();engine.close()
    kinds=[e['type'] for e in events]
    assert kinds.index('word')<kinds.index('sentence')
    sentences=[e for e in events if e['type']=='sentence' and e['status']=='committed']
    assert len(sentences)==1 and sentences[0]['text']=='我想睡觉。'
    assert len(translations)==1 and translations[0][0].shape[1:]==(133,2)
    summary=next(e for e in events if e['type']=='summary')
    assert summary['words_emitted']>=1 and summary['window_count']>0
    assert summary['quality_rejected_frames']==0
    assert summary['mean_top_probability'] is not None
    assert summary['top_window_classes']


def test_static_person_never_reaches_translation_even_if_classifier_guesses_a_word():
    engine,session,events,translations=setup(moving=False)
    for i in range(25):feed(engine,i)
    engine.finish();engine.close()
    assert not translations
    assert not any(e['type'] in {'word','sentence'} for e in events)


def test_interrupted_input_is_not_flushed_as_a_complete_sentence():
    engine,session,events,translations=setup()
    for i in range(10):feed(engine,i)
    feed(engine,20);engine.cancel();engine.close()
    assert not translations
    assert any(e['type']=='utterance_reset' for e in events)


def test_advice_failure_does_not_interrupt_words_or_the_original_translation():
    engine,session,events,translations=setup()
    def bad_advice(**kwargs):raise RuntimeError('fixture')
    engine.assister=SimpleNamespace(submit=bad_advice)
    for i in range(25):feed(engine,i)
    engine.finish();engine.close()
    assert any(e['type']=='sentence' and e['status']=='committed' for e in events)
    assert any(e['type']=='assistance' and e['status']=='unavailable' for e in events)


def test_sentence_translation_waits_for_input_debt_without_losing_previous_sentence():
    engine,session,events,translations=setup();session.pending_frames=32
    for i in range(25):feed(engine,i)
    assert not translations
    assert any(e['type']=='sentence' and e['status']=='pending' for e in events)
    pending_id=next(e['utterance_id'] for e in events if e['type']=='sentence')
    # Input resumes in the next utterance while the completed previous one waits.
    seen=[];native=engine.translator
    def record(*args,**kwargs):seen.append(engine.frames);return native(*args,**kwargs)
    engine.translator=record
    session.pending_frames=0;feed(engine,25)
    assert len(translations)==1
    assert seen==[26]  # Process the already-dequeued frame before lower-priority translation.
    assert any(e['type']=='sentence' and e['status']=='committed' and e['utterance_id']==pending_id for e in events)
    engine.finish();engine.close()


def test_waiting_translation_deadline_and_cancel_do_not_manufacture_a_sentence(monkeypatch):
    clock=[100.];monkeypatch.setattr(m.time,'monotonic',lambda:clock[0])
    engine,session,events,translations=setup();session.pending_frames=32
    for i in range(25):feed(engine,i)
    clock[0]+=2;feed(engine,25)
    assert not translations
    assert any(e['type']=='sentence' and e['status']=='rejected' and e.get('reason')=='translation_wait_limit' for e in events)
    assert engine.translation_wait_max_ms>=2000
    engine.cancel();session.pending_frames=0;engine.finish();engine.close()
    assert not translations


def test_natural_eof_drains_deferred_translation_and_cancel_discards_it():
    for cancel in [False,True]:
        engine,session,events,translations=setup();session.pending_frames=32
        for i in range(25):feed(engine,i)
        assert not translations
        if cancel:engine.cancel()
        engine.finish();engine.close()
        assert len(translations)==(0 if cancel else 1)


def test_bounded_translation_queue_preserves_earlier_utterances_and_runs_when_idle(monkeypatch):
    monkeypatch.setattr(m.time,'monotonic',lambda:100.)
    engine,session,events,translations=setup();session.pending_frames=32
    for cycle in range(3):
        for i in range(25):feed(engine,cycle*25+i,image_index=i)
        engine.boundary()
    assert not translations and engine.translation_queue_peak==2
    assert any(e['type']=='sentence' and e.get('reason')=='translation_queue_limit' for e in events)
    pending=[e['utterance_id'] for e in events if e['type']=='sentence' and e['status']=='pending']
    session.pending_frames=0;engine.idle()
    committed=[e['utterance_id'] for e in events if e['type']=='sentence' and e['status']=='committed']
    assert committed==pending[:2] and len(translations)==2
    engine.cancel();engine.close()

def test_pose_segment_is_translated_without_any_slrt_word_when_opted_in():
    engine,session,events,translations=setup(runtime=BlankRuntime(),translate_without_words=True)
    for i in range(25):feed(engine,i)
    engine.finish();engine.close()
    assert len(translations)==1
    sentences=[e for e in events if e['type']=='sentence' and e['status']=='committed']
    assert len(sentences)==1 and sentences[0]['text']=='我想睡觉。'
    assert sentences[0]['predicted_gloss']==[]
    assert not any(e['type']=='word' for e in events)
    summary=next(e for e in events if e['type']=='summary')
    assert summary['words_emitted']==0
    assert summary['blank_windows']==summary['window_count']>0


def test_blank_classifier_still_produces_no_sentence_without_the_opt_in():
    engine,session,events,translations=setup(runtime=BlankRuntime())
    for i in range(25):feed(engine,i)
    engine.finish();engine.close()
    assert not translations
    assert not any(e['type']=='sentence' for e in events)

def test_adaptive_stride_raises_under_backlog_and_returns_only_after_a_calm_window():
    engine,_,_,_=setup(adaptive_stride=True)
    assert engine.stream.stride==2
    engine.adapt_stride(48)
    assert engine.stream.stride==8

    for _ in range(59):engine.adapt_stride(4)
    assert engine.stream.stride==8
    engine.adapt_stride(4)
    assert engine.stream.stride==2
    assert engine.max_stride==8 and engine.stride_changes[-1]['stride']==2
    engine.close()

def test_translation_is_not_starved_by_a_small_backlog():
    engine,session,events,translations=setup()
    session.pending_frames=1
    for i in range(25):feed(engine,i)
    assert len(translations)==1
    assert any(e['type']=='sentence' and e['status']=='committed' for e in events)
    engine.close()


def test_heavy_backlog_yields_the_gpu_before_the_translation_wait_limit():
    engine,session,events,translations=setup()
    session.pending_frames=20
    for i in range(25):feed(engine,i)
    assert not translations
    engine._translations[0]['queued']-=1.01
    engine._drain_translations()
    assert len(translations)==1
    engine.close()


class TailRuntime(Runtime):
    def predict(self, images, keypoints):
        # The 16-frame window has its anchor at offset seven.
        word = int(images[7,0,0,0]) >= 12
        return np.array([.01,.99] if word else [.99,.01],np.float32), {}


def test_words_only_finish_saves_the_gloss_from_tail_windows():
    engine, _, events, _ = setup(runtime=TailRuntime(), fps=30, sentence_translation=False,
                                 config=SLRTConfig(stride=2, vote_size=3))
    engine.stream.frontend.extract = lambda _, frame_index, **__: pose(frame_index * 5, high=True)
    try:
        for index in range(18):
            feed(engine, index)
        assert not any(event['type'] == 'word' for event in events)
        engine.finish()
        segments = [event for event in events if event['type'] == 'word_segment']
        assert [event['glosses'] for event in segments] == [['我']]
        word = segments[0]['word_evidence'][0]
        assert word['gloss'] == '我' and word['candidates'][0]['gloss'] == '我'
        assert 0 <= word['time_range'][0] <= word['time_range'][1] <= 17 / 30
        assert not any(event['type'] == 'sentence' for event in events)
        assert events[-1]['type'] == 'summary'
    finally:
        engine.close()


def test_words_only_long_segment_saves_only_already_final_words():
    class RuntimeWithEnding(Runtime):
        def predict(self, images, keypoints):
            if int(images[7, 0, 0, 0]) < 14:
                return super().predict(images, keypoints)
            return BlankRuntime().predict(images, keypoints)

    engine, _, events, _ = setup(runtime=RuntimeWithEnding(), fps=30, sentence_translation=False)
    engine.tracker.max_frames = 28
    engine.stream.frontend.extract = lambda _, frame_index, **__: pose(frame_index * 5, high=True)
    try:
        for i in range(42):
            feed(engine, i)
        segments = [event for event in events if event['type'] == 'word_segment']
        assert [(s['glosses'], s['reason'], s['interrupted']) for s in segments] == [
            (['我'], 'utterance_limit', True)]
        assert segments[0]['frame_start'] == 0
        assert segments[0]['frame_end'] == 27
        assert engine.tracker.resyncing
    finally:
        engine.close()


def test_complete_word_segment_enqueues_draft_after_publishing_the_original():
    engine, _, events, _ = setup(fps=30, sentence_translation=False)
    engine.stream.frontend.extract = lambda _, frame_index, **__: pose(frame_index * 5, high=True)
    calls = []
    def submit(**kwargs):
        assert events[-1]['type'] == 'word_segment'
        calls.append(kwargs)
    engine.assister = SimpleNamespace(submit=submit)
    try:
        for i in range(26):
            feed(engine, i)
        assert not calls
        engine.finish()
        assert len(calls) == 1
        assert [item['gloss'] for item in calls[0]['word_evidence']] == ['我']
        assert events[-1]['type'] == 'summary'
    finally:
        engine.close()


def test_words_only_seals_on_sustained_blank_after_new_words_stop_despite_pose_motion():
    class RuntimeWithQuietTail(Runtime):
        vocabulary = ('<blank>', '前词', '后词')

        def predict(self, images, keypoints):
            anchor = int(images[7, 0, 0, 0])
            label = 1 if anchor < 16 else 2 if 24 <= anchor < 40 else 0
            return np.eye(3, dtype=np.float32)[label], {}

    engine, _, events, _ = setup(runtime=RuntimeWithQuietTail(), fps=30, sentence_translation=False)
    engine.stream.frontend.extract = lambda _, frame_index, **__: pose((frame_index % 2) * 6, high=True)
    jobs = []
    engine.assister = SimpleNamespace(submit=lambda **job: jobs.append(job))
    try:
        for i in range(85):
            feed(engine, i)
        assert [row['gloss'] for row in events if row.get('status') == 'final'] == ['前词', '后词']
        assert not jobs
        for i in range(85, 110):
            feed(engine, i)
        saved = [row for row in events if row['type'] == 'word_segment']
        assert [(row['reason'], row['glosses']) for row in saved] == [('word_pause', ['前词', '后词'])]
        assert len(jobs) == 1
        assert [word['gloss'] for word in jobs[0]['word_evidence']] == saved[0]['glosses']
    finally:
        engine.close()


@pytest.mark.parametrize('terminal,lost_last_pose', [('finish', False), ('boundary', False), ('finish', True)])
def test_valid_motion_drains_tail_even_without_a_word_before_the_boundary(terminal, lost_last_pose):
    engine, _, events, translations = setup(runtime=TailRuntime(), fps=30,
                                              config=SLRTConfig(stride=2,vote_size=3))
    engine.stream.frontend.extract = lambda image, frame_index, **_: (
        None if lost_last_pose and frame_index == 17 else pose(frame_index*5, high=True))
    for index in range(18):
        feed(engine,index)
    assert engine.tracker.active and not any(e['type']=='word' for e in events)
    getattr(engine,terminal)()
    committed = [e for e in events if e['type']=='sentence' and e['status']=='committed']
    assert len(committed) == len(translations) == 1
    assert committed[0]['predicted_gloss'] == ['我']
    assert committed[0]['frame_indices'] == list(range(17 if lost_last_pose else 18))
    assert [e['gloss'] for e in events if e['type']=='word' and e['status']=='final'] == ['我']
    assert engine.window_count == 9
    engine.close()


class GapRuntime(Runtime):
    vocabulary = ('<blank>', '前词', '后词')

    def __init__(self, keep_prefix_open=False):
        self.blank_start = 20 if keep_prefix_open else 6

    def predict(self, images, keypoints):
        index = int(images[7,0,0,0])
        token = 1 if index < self.blank_start else 2 if index >= 21 else 0
        scores = np.zeros(3,np.float32)
        scores[token] = 1
        return scores, {}


def test_hard_gap_preserves_published_final_words_without_sending_a_truncated_draft():
    engine, _, events, _ = setup(runtime=GapRuntime(), fps=30, sentence_translation=False)
    engine.stream.frontend.extract = lambda _, frame_index, **__: pose((frame_index % 2) * 6, high=True)
    jobs = []
    engine.assister = SimpleNamespace(submit=lambda **job: jobs.append(job))
    try:
        for index in (*range(20), *range(22, 44)):
            feed(engine, index)
        saved = [row for row in events if row['type'] == 'word_segment']
        assert [(row['glosses'], row['interrupted']) for row in saved] == [(['前词'], True)]
        assert saved[0]['reason'] == 'input_discontinuity' and saved[0]['frame_end'] == 19
        assert not jobs
        engine.finish()
        assert [word['gloss'] for word in jobs[0]['word_evidence']] == ['后词']
    finally:
        engine.close()


@pytest.mark.parametrize('pose_loss', [False, True])
@pytest.mark.parametrize('keep_prefix_open', [False, True])
def test_one_missing_frame_keeps_evidence_but_windows_do_not_cross_the_gap(pose_loss, keep_prefix_open):
    engine, _, events, translations = setup(runtime=GapRuntime(keep_prefix_open), fps=30)
    engine.stream.frontend.extract = lambda image, frame_index, **_: (
        None if pose_loss and frame_index == 20 else pose(frame_index*5, high=True))
    windows = []
    handle_window = engine.stream.window_sink

    def record(window):
        windows.append(window['source_frame_indices'])
        handle_window(window)

    engine.stream.window_sink = record
    for index in range(42):
        if index != 20 or pose_loss:
            feed(engine,index)
    engine.finish()
    recovery = [e for e in events if e['type']=='input_recovered']
    assert [(e['missing_frame_index'],e['resumed_frame_index']) for e in recovery] == [(20,21)]
    assert recovery[0]['reason'] == ('pose_quality' if pose_loss else 'input_discontinuity')
    assert not any(e['type']=='utterance_reset' for e in events)
    assert all(max(indices)<20 or min(indices)>20 for indices in windows)
    prefix = next(e for e in events if e['type']=='word' and e['status']=='final' and e['gloss']=='前词')
    assert prefix['reason'] == 'run_ended'
    assert prefix['evidence_time_range'][1] < 20/30
    assert len(translations) == 1
    sentence = next(e for e in events if e['type']=='sentence' and e['status']=='committed')
    assert sentence['predicted_gloss'] == ['前词','后词']
    assert sentence['frame_indices'] == [i for i in range(42) if i != 20]
    assert engine.performance()['quality_rejected_frames'] == int(pose_loss)
    assert engine.performance()['dropped_input_frames'] == int(not pose_loss)
    engine.close()


@pytest.mark.parametrize('missing,pose_loss,extra_pause', [
    ({20,21}, False, 0), ({20,21}, True, 0), ({20,35}, False, 0), ({20}, False, .2),
])
def test_larger_or_repeated_gap_discards_old_sentence_and_starts_fresh(missing, pose_loss, extra_pause):
    engine, _, events, _ = setup(runtime=GapRuntime(), fps=30)
    engine.stream.frontend.extract = lambda image, frame_index, **_: (
        None if pose_loss and frame_index in missing else pose(frame_index*5, high=True))
    for index in range(64):
        if index not in missing or pose_loss:
            feed(engine,index,timestamp=index/30+(extra_pause if index > 20 else 0))
    engine.finish()
    resets = [e for e in events if e['type']=='utterance_reset']
    assert [e['reason'] for e in resets] == ['pose_quality' if pose_loss else 'input_discontinuity']
    sentence = next(e for e in events if e['type']=='sentence' and e['status']=='committed')
    assert sentence['frame_indices'] == list(range(max(missing)+1,64))
    assert sentence['predicted_gloss'] == ['后词']
    assert engine.performance()['quality_rejected_frames'] == (len(missing) if pose_loss else 0)
    engine.close()


def test_one_hand_movement_can_publish_decoded_words():
    engine, _, events, _ = setup(fps=30)

    def extract(image, frame_index, **_):
        points = pose(high=True)
        points[91:112,0] = 130
        points[112:,0] = 295
        points[115:130,0] += frame_index*4
        return points

    engine.stream.frontend.extract = extract
    for index in range(28):
        feed(engine,index)
    engine.finish()
    assert [e['gloss'] for e in events if e['type']=='word' and e['status']=='final'] == ['我']
    engine.close()


def test_one_word_continuing_after_a_recoverable_gap_keeps_its_event_id():
    engine, _, events, _ = setup(fps=30)
    engine.stream.frontend.extract = lambda image, frame_index, **_: pose(frame_index*5, high=True)
    for index in range(45):
        if index != 20:
            feed(engine,index)
    engine.finish()
    words = [e for e in events if e['type']=='word']
    assert len([e for e in words if e['status']=='final']) == 1
    assert len({e['event_id'] for e in words}) == 1
    assert not any(e['status']=='retracted' for e in words)
    engine.close()


def test_sampling_trace_distinguishes_pose_rejection_windows_and_translation_inputs():
    rows = []
    trace = SimpleNamespace(record=lambda stage, **fields: rows.append(dict(fields, stage=stage)))
    engine, _, _, translations = setup(fps=30, sampling_trace=trace)
    engine.stream.frontend.extract = lambda image, frame_index, **_: (
        None if frame_index == 20 else pose(frame_index*5, high=True))
    for index in range(38):
        feed(engine,index)
    engine.finish()
    assert [r['frame_index'] for r in rows if r['stage']=='pose' and r['status']=='rejected'] == [20]
    windows = [r for r in rows if r['stage']=='slrt_window']
    assert any(r['eos_padding'] for r in windows)
    assert all(20 not in r['source_frame_indices'] for r in windows)
    translation = next(r for r in rows if r['stage']=='translation_input')
    assert translation['frame_indices'] == [i for i in range(38) if i != 20]
    assert len(translations) == 1
    engine.close()
