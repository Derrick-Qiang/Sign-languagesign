"""SLRT live words and Uni-Sign sentence translation over one pose stream."""
from __future__ import annotations

import time
from collections import deque
import numpy as np

from slbridge.recognition.runtime_contracts import InferenceRequest
from slbridge.slrt.stream import SLRTStream
from slbridge.realtime.segment import UtteranceBuffer
from slbridge.realtime.review import expansion_hint


_POSE_LOSS_MESSAGE = '暂未看清单个手语者的双手，正在重新积累动作。'


class RealtimeEngine:
    def __init__(self, session, runtime, frontend, config, *, translator=None, fps=30,
                 pause_seconds=.8, max_seconds=8, max_pose_frames=256, assister=None, model_info=None,
                 translate_without_words=False, adaptive_stride=False, pose_sink=None):
        if type(translate_without_words) is not bool:
            raise ValueError('translate_without_words must be a bool')
        if type(adaptive_stride) is not bool:
            raise ValueError('adaptive_stride must be a bool')
        self.session, self.translator, self.assister = session, translator, assister
        self._sampling_trace = getattr(session, 'sampling_trace', None)
        self._pose_sink = pose_sink
        self.translate_without_words = translate_without_words
        self.adaptive_stride = adaptive_stride
        self.max_stride = int(config.stride)
        self.stride_changes = []
        self._calm_frames = 0
        self.tracker = UtteranceBuffer(fps=fps, pause_seconds=pause_seconds, max_seconds=max_seconds,
                                       max_frames=max_pose_frames, require_words=False)
        self.stream = SLRTStream(runtime, frontend, config,
                                 event_sink=self._word, window_sink=self._window)
        self.info = dict(model_info or {}, sign_language='csl',
                         task='incremental_gloss_with_sentence_translation' if translator is not None else 'incremental_gloss',
                         input_protocol='shared_rtmpose133_square320_ref512_v1',
                         idle_gating=translator is None,
                         sentence_translation=translator is not None)
        self.utterance_id = 0
        self._words = {}
        self.words_emitted = 0
        self.window_count = self.blank_windows = 0
        self.top_probability_sum = 0.
        self.top_window_classes = {}
        self._current = self._previous = None
        self._last_pose = None
        self._activity = 'idle'
        self._idle_context = deque(maxlen=config.window_size)
        self._idle_origin_frame = None
        self._motion_anchor_frame = None
        self.idle_pose_frames = 0
        self._recovered_gap = False
        self._max_gap_seconds = min(.5, config.max_gap_seconds)
        self._flush_start = None
        self._changed = self._blank = self._flushing = self._quality_lost = False
        self._blank_since = None
        self._blank_seconds = 0.
        self._overflow_noticed = False
        self.frames = self.gaps = self.sentences = 0
        self.quality_rejected_frames = self.recovered_input_gaps = self.recovered_pose_gaps = 0
        self.review_hints = 0
        self._timings = {}
        self._timing_cursor = None
        self.canonical_frames_reused = 0
        self._translations = deque()
        self.translation_deferred = self.translation_rejected = 0
        self.translation_queue_peak = 0
        self.translation_wait_max_ms = 0.
        # Word-event accounting separates model silence from engine-side gating.
        self.word_events = 0
        self.word_events_retracted = 0
        self.words_gated_inactive = 0

    def _word(self, event):
        self.word_events += 1
        key = str(event['event_id'])
        if event['status'] == 'retracted':
            self.word_events_retracted += 1
            if key not in self._words:
                return
            self._words.pop(key, None)
        else:
            if self._flushing and event['time_range'][1] < self._flush_start:
                return
            if not self.tracker.active and not self._flushing:
                # Decoded word dropped because the segmenter is not active
                # (idle before motion, or resyncing). Counted for diagnosis so a
                # missing word can be told apart from model silence.
                self.words_gated_inactive += 1
                if self._sampling_trace is not None:
                    self._sampling_trace.record('word_gated', utterance_id=self.utterance_id,
                                                frame_index=self._current.packet.frame_index if self._current else None,
                                                tracker_state=self.tracker.state, status=event['status'])
                return
            if key not in self._words:
                self._changed = True
                self.words_emitted += 1
            self._words[key] = dict(event)
        self.session.emit('word', utterance_id=self.utterance_id,
                          input_frame_index=self._current.packet.frame_index if self._current else None,
                          client_capture_ms=self._current.capture_ms if self._current else None, **event)

    def _window(self, value):
        top_id = int(value['top_id'])
        self._blank = top_id == 0
        if self.translator is None and not value['eos_padding']:
            if self._blank:
                stamp = value['available_time']
                if self._blank_since is None:
                    self._blank_since = stamp
                self._blank_seconds = stamp - self._blank_since
            else:
                self._blank_since = None
                self._blank_seconds = 0.
        self.window_count += 1
        self.blank_windows += bool(self._blank)
        self.top_probability_sum += float(value.get('top_probability') or 0.)
        self.top_window_classes[top_id] = self.top_window_classes.get(top_id, 0) + 1
        if self._sampling_trace is not None:
            self._sampling_trace.record(
                'slrt_window', utterance_id=self.utterance_id, anchor_frame=value['anchor_frame'],
                source_frame_indices=value['source_frame_indices'], stride=self.stream.stride,
                eos_padding=value['eos_padding'], left_edge_repeats=value['left_edge_repeats'],
                right_edge_repeats=value['right_edge_repeats'], blank=self._blank,
                available_time=value['available_time'], blank_seconds=self._blank_seconds,
                window_total_ms=value.get('window_total_ms'))

    def _collect_timings(self):
        current = self.stream.result()
        previous = self._timing_cursor
        if previous is None or previous['session_id'] != current['session_id']:
            previous = {'timings': {}, 'canonical_frames_reused': 0}
        for name, row in current['timings'].items():
            total, count = self._timings.get(name, (0.,0))
            old = previous['timings'].get(name, {'total': 0., 'count': 0})
            self._timings[name] = total+row['total']-old['total'], count+row['count']-old['count']
        self.canonical_frames_reused += current['canonical_frames_reused']-previous['canonical_frames_reused']
        self._timing_cursor = {k: current[k] for k in ('session_id','timings','canonical_frames_reused')}

    def performance(self):
        """Worker-owned snapshot; repeated reads must not add the same timings."""
        self._collect_timings()
        return dict(frames_processed=self.frames, dropped_input_frames=self.gaps,
             quality_rejected_frames=self.quality_rejected_frames,
             recovered_input_gaps=self.recovered_input_gaps, recovered_pose_gaps=self.recovered_pose_gaps,
             idle_pose_frames=self.idle_pose_frames,
             windows_processed=self.window_count, words_emitted=self.words_emitted,
             window_count=self.window_count, blank_windows=self.blank_windows,
             mean_top_probability=(self.top_probability_sum/self.window_count if self.window_count else None),
             top_window_classes=sorted(self.top_window_classes.items(), key=lambda item: -item[1])[:5],
             translation_deferred=self.translation_deferred, translation_rejected=self.translation_rejected,
             translation_queue_peak=self.translation_queue_peak, translation_wait_max_ms=self.translation_wait_max_ms,
             canonical_frames_reused=self.canonical_frames_reused,
             current_stride=self.stream.stride, max_stride=self.max_stride,
             stride_changes=self.stride_changes[-8:],
             review_hints=self.review_hints,
             word_events=self.word_events, word_events_retracted=self.word_events_retracted,
             words_gated_inactive=self.words_gated_inactive,
             tracker_state=self.tracker.state, resync_reason=self.tracker.resync_reason,
             sentences=self.sentences, timings={k: dict(total_ms=v[0], count=v[1],
             mean_ms=v[0]/v[1] if v[1] else None) for k,v in self._timings.items()})

    def _clear_utterance_stream(self):
        self._collect_timings()
        self.stream.reset()
        self._words.clear()
        self._idle_context.clear()
        self._idle_origin_frame = self._motion_anchor_frame = None
        self._last_pose = None
        self._recovered_gap = False
        self._blank = False
        self._blank_since = None
        self._blank_seconds = 0.

    def _reset(self, reason, message):
        if self.translator is None and reason in ('pose_quality', 'input_discontinuity') and self.tracker.active:
            self._save_word_segment(self._final_words(), self.tracker.segment_start_frame,
                                    self._last_pose.frame_index, reason=reason, interrupted=True)
        self._clear_utterance_stream()
        self.tracker.reset()
        if reason in ('pose_quality', 'input_discontinuity'):
            self._activity = 'input_interrupted'
        self.session.emit('utterance_reset', utterance_id=self.utterance_id, reason=reason, message=message,
                          frame_index=self._current.packet.frame_index if self._current else None)
        self.utterance_id += 1

    def adapt_stride(self, pending_frames):
        if not self.adaptive_stride:
            return
        limit = self.stream.config.window_size
        target = self.stream.base_stride
        if pending_frames >= 48:
            target = min(8, limit)
        elif pending_frames >= 24:
            target = min(6, limit)
        if target > self.stream.stride:
            self._set_stride(target)
            self._calm_frames = 0
        elif target < self.stream.stride:
            self._calm_frames += 1
            if self._calm_frames >= 60:
                self._set_stride(target)
                self._calm_frames = 0
        else:
            self._calm_frames = 0

    def _set_stride(self, value):
        if self.stream.set_stride(value):
            self.max_stride = max(self.max_stride, value)
            self.stride_changes.append(dict(frame=self.frames, stride=value))
            del self.stride_changes[:-16]

    def _can_recover_gap(self, packet):
        # Allow one missing slot per active utterance, within two nominal frame
        # intervals (rounded to the nearest slot). Keep real timestamps and poses.
        if self._last_pose is None or not self.tracker.active or self._recovered_gap:
            return False
        elapsed = packet.timestamp-self._last_pose.timestamp
        return 0 < elapsed <= self._max_gap_seconds and elapsed*self.tracker.fps < 2.5

    def _feed_gloss_stream(self, packet, observation, *, active, recovering):
        if self.translator is None:
            if not active:
                if not self.tracker.resyncing:
                    if self._idle_origin_frame is None:
                        self._idle_origin_frame = packet.frame_index
                    self._idle_context.append((packet, observation, self.tracker.motion_run))
                    self.idle_pose_frames += 1
                return
            if self._idle_context:
                onset = self.tracker.motion_start_frame
                # Preserve the stride grid and include the first window that sees new motion.
                stride = self.stream.stride
                phase = (onset - self._idle_origin_frame) % stride
                self._motion_anchor_frame = onset - phase
                if phase > self.stream.config.window_size // 2:
                    self._motion_anchor_frame += stride
            for prior, prior_pose, motion_run in self._idle_context:
                self.stream.feed(prior, pose_observation=prior_pose,
                                 context_only=prior.frame_index < self._motion_anchor_frame,
                                 motion_run=motion_run)
            self._idle_context.clear()
        motion_run = self.tracker.motion_run if self.translator is None else None
        before_anchor = (self._motion_anchor_frame is not None
                         and packet.frame_index < self._motion_anchor_frame)
        self.stream.feed(packet, pose_observation=observation, preserve_voted_word=recovering,
                         context_only=before_anchor, motion_run=motion_run)

    def feed(self, decoded):
        packet = decoded.packet
        previous = self._previous
        if previous is not None and (packet.source_id != previous.source_id or
                                    packet.frame_index <= previous.frame_index or
                                    packet.timestamp <= previous.timestamp):
            raise ValueError('Live frames must increase within one source')
        self._current = decoded
        self._previous = packet
        self.frames += 1
        skipped = packet.frame_index-previous.frame_index-1 if previous is not None else 0
        self.gaps += skipped
        missing = packet.frame_index-self._last_pose.frame_index-1 if self._last_pose is not None else 0
        recovering = missing == 1 and self._can_recover_gap(packet)
        source_break = previous is not None and (
            packet.timestamp-previous.timestamp > self._max_gap_seconds or (skipped and not recovering))
        pose_break = missing > 0 and not recovering
        if source_break:
            self._reset('input_discontinuity', '画面帧出现中断，当前未完成句已作废。')
        elif pose_break:
            self._reset('pose_quality', _POSE_LOSS_MESSAGE)

        self._changed = False
        pose_started = time.perf_counter() if self._sampling_trace is not None else None
        observation = self.stream.extract_pose(packet)
        _, points = observation
        if self._pose_sink is not None:
            self._pose_sink(packet, points)
        if self._sampling_trace is not None:
            self._sampling_trace.record('pose', frame_index=packet.frame_index, utterance_id=self.utterance_id,
                                        status='accepted' if points is not None else 'rejected',
                                        pose_ms=(time.perf_counter()-pose_started)*1000)
        if points is None:
            self.quality_rejected_frames += 1
            # Keep the valid prefix until we see the next packet or a real EOF.
            # Feeding an unusable pose would destroy the pending right context.
            if not missing and self._can_recover_gap(packet):
                self._drain_translations()
                return
            if not (self._quality_lost or source_break or pose_break):
                self._reset('pose_quality', _POSE_LOSS_MESSAGE)
            self._quality_lost = True
            self._drain_translations()
            return
        self._quality_lost = False
        if recovering:
            self._recovered_gap = True
            self._blank = False
            self._blank_since = None
            self._blank_seconds = 0.
            if skipped:
                self.recovered_input_gaps += 1
            else:
                self.recovered_pose_gaps += 1
            self.session.emit('input_recovered', utterance_id=self.utterance_id,
                              reason='input_discontinuity' if skipped else 'pose_quality',
                              missing_frame_index=packet.frame_index-1, resumed_frame_index=packet.frame_index)
        self._last_pose = packet
        segment_start = self.tracker.segment_start_frame
        active = self.tracker.collect(packet, points, resume_after_gap=recovering)
        # The stream breaks its own window at an index gap. No RGB or pose
        # samples are repeated across the gap, even when the utterance survives.
        self._feed_gloss_stream(packet, observation, active=active, recovering=recovering)
        segment = None
        if active and not recovering:
            settled_blank_seconds = None
            if self.translator is None:
                settled_blank_seconds = 0.
                if self._blank_seconds >= 2 * self.tracker.pause_seconds and all(
                        word['status'] == 'final' for word in self._words.values()):
                    settled_blank_seconds = self._blank_seconds
                if self._sampling_trace is not None and packet.frame_index % max(1, int(self.tracker.fps / 4)) == 0:
                    evidence = self.tracker.pause_evidence()
                    if self._changed:
                        evidence['last_new_word'] = packet.timestamp
                    self._sampling_trace.record('segment_progress', utterance_id=self.utterance_id,
                                                frame_index=packet.frame_index, source_timestamp=packet.timestamp,
                                                word_count=len(self._words), blank_seconds=self._blank_seconds,
                                                **evidence)
            segment = self.tracker.take_if_paused(has_words=bool(self._words),
                                                  word_changed=self._changed, blank=self._blank,
                                                  settled_blank_seconds=settled_blank_seconds)
        if self.tracker.overflowed and not self._overflow_noticed:
            # Do not translate a truncated prefix or restart in its middle.
            self._overflow_noticed = True
            if self.translator is None:
                self._save_word_segment(self._final_words(), segment_start, packet.frame_index - 1,
                                        reason='utterance_limit', interrupted=True)
                self._clear_utterance_stream()
            else:
                self.stream.interrupt('utterance_limit')
                self._words.clear()
            self.session.emit('utterance_reset', utterance_id=self.utterance_id, reason='utterance_limit',
                              frame_index=packet.frame_index,
                              message='这段较长，请分段表达或点击结束本段。')
            self.utterance_id += 1
        if not self.tracker.overflowed:
            self._overflow_noticed = False
        if segment is not None:
            self._translate(segment)
        if self.translator is None and self.tracker.state != self._activity:
            self._activity = self.tracker.state
            self.session.emit('activity', state=self._activity)
        self._drain_translations()

    def _final_words(self, since=0.):
        return [word for word in self._words.values()
                if word['status'] == 'final' and word['time_range'][1] >= since]

    def _save_word_segment(self, words, frame_start, frame_end, *, reason, interrupted=False):
        if not words:
            return
        keys = ('gloss', 'time_range', 'evidence_time_range', 'score', 'soft_blank', 'candidates')
        evidence = [{key: word[key] for key in keys} for word in words]
        self.session.emit('word_segment', utterance_id=self.utterance_id,
                          glosses=[word['gloss'] for word in words], word_evidence=evidence,
                          reason=reason, frame_start=frame_start, frame_end=frame_end, interrupted=interrupted)
        if self.assister is not None and not interrupted and not self.session.cancelled:
            try:
                self.assister.submit(utterance_id=self.utterance_id, revision=1, word_evidence=evidence)
            except Exception:
                self.session.emit('assistance', utterance_id=self.utterance_id, revision=1,
                                  kind='gloss_draft', status='unavailable', text='', reason='submission_failed')

    def _translate(self, segment):
        if self.session.cancelled:
            return
        # A declared utterance boundary is explicit, distinct from cancellation.
        first, last = segment.samples[0], segment.samples[-1]
        self._flush_start = first.timestamp
        self._flushing = True
        try:
            self.stream.flush()
        finally:
            self._flushing = False
            self._flush_start = None
        words = self._final_words(first.timestamp)
        utterance = self.utterance_id
        if self.translator is None:
            self._save_word_segment(words, first.index, last.index, reason=segment.reason)
        elif words or self.translate_without_words:
            self.session.emit('sentence', utterance_id=utterance, revision=1, status='pending', text='',
                              reason=segment.reason, start_seconds=first.timestamp, end_seconds=last.timestamp)
            job=dict(utterance=utterance,segment=segment,evidence=[word['gloss'] for word in words],queued=time.monotonic(),
                     points=np.stack([s.keypoints for s in segment.samples]))
            if len(self._translations)>=2:
                self._reject_translation(job,'translation_queue_limit')
            else:
                self._translations.append(job)
                self.translation_queue_peak=max(self.translation_queue_peak,len(self._translations))
                self.translation_deferred+=getattr(self.session,'pending_frames',0)>16
        self._clear_utterance_stream()
        self.utterance_id += 1
        self._drain_translations()

    def _reject_translation(self,job,reason):
        self.translation_rejected+=1
        self.session.emit('sentence',utterance_id=job['utterance'],revision=1,status='rejected',text='',
                          reason=reason,message='本句翻译未及时完成，请核对实时词或分句重试。')

    def _drain_translations(self,*,force=False):
        while self._translations and not self.session.cancelled:
            job=self._translations[0]
            wait_ms=(time.monotonic()-job['queued'])*1000
            self.translation_wait_max_ms=max(self.translation_wait_max_ms,wait_ms)
            if wait_ms>=1500:
                self._translations.popleft();self._reject_translation(job,'translation_wait_limit');continue
            # Keep one native/GPU owner. Service accumulated input before spending
            # the next burst on Uni-Sign; do not enlarge the input queue to hide debt.
            if not force and getattr(self.session,'pending_frames',0)>16 and wait_ms<1000:
                return
            self._translations.popleft()
            utterance,segment,evidence=job['utterance'],job['segment'],job['evidence']
            first,last=segment.samples[0],segment.samples[-1]
            request = InferenceRequest(f'live-{self.session.session_id}-{utterance}', sign_language='csl',
                 session_id=self.session.session_id, source_epoch=self.session.source_epoch,
                 expected_task_type='text', cancellation=self.session.cancellation,
                 deadline_monotonic=time.monotonic()+10)
            points = job['points']
            frame_indices = [sample.index for sample in segment.samples]
            if self._sampling_trace is not None:
                self._sampling_trace.record('translation_input', utterance_id=utterance,
                                            frame_indices=frame_indices, reason=segment.reason,
                                            translation_wait_ms=wait_ms)
            started = time.perf_counter()
            text, details = self.translator(points[:,:,:2], points[:,:,2], width=512, height=512, request=request)
            request.check_active()
            hint = expansion_hint(evidence,text)
            self.session.emit('sentence', utterance_id=utterance, revision=1,
                 status='committed' if text else 'rejected', text=text, predicted_gloss=evidence,
                 review_hint=hint,
                 reason=segment.reason, start_seconds=first.timestamp, end_seconds=last.timestamp,
                 frame_start=first.index, frame_end=last.index,
                 frame_indices=frame_indices,
                 translation_wait_ms=wait_ms,
                 translation_ms=(time.perf_counter()-started)*1000,
                 input_protocol=self.info['input_protocol'], details=details)
            self.sentences += bool(text)
            self.review_hints += bool(hint)
            if self.assister is not None and text:
                try:
                    self.assister.submit(utterance_id=utterance, revision=1, glosses=evidence, text=text)
                except Exception:
                    self.session.emit('assistance',utterance_id=utterance,revision=1,status='unavailable',
                                      text='本次辅助核对未完成，原译文已保留。')

    def boundary(self):
        segment = self.tracker.take('manual')
        if segment is not None:
            self._translate(segment)
            if self.translator is None and self._activity != 'idle':
                self._activity = 'idle'
                self.session.emit('activity', state='idle')
            return 'sealed'
        self._reset('manual_empty', '本句未积累到有效动作，已重新开始。')
        return 'empty'

    def idle(self):
        self._drain_translations()

    def finish(self):
        segment = self.tracker.take('natural_eof')
        if segment is not None:
            self._translate(segment)
        self._drain_translations(force=True)
        self.session.emit('summary', **self.performance())

    def cancel(self):
        self._translations.clear()
        self.tracker.reset()
        self.stream.interrupt('cancelled')
        self._words.clear()

    def close(self):
        self._translations.clear()
        self.stream.close()
