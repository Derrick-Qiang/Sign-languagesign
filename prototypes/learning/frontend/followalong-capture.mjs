// Framing is the course preview's existing shoulder-width guide. Activity is
// the browser counterpart of MediaPipeActivityObserver in capture/segmentation.py.
const SETTLE_SECONDS = .30;
const START_SECONDS = .12;
const CSL_START_CONFIRM_SECONDS = .35;
const MIN_ACTION_SECONDS = .25;
const REST_SECONDS = .90;
const CONFIRMED_REST_SECONDS = .80;
const CONFIRMED_REST_MAX_FRAME_GAP = .20;
const QUALITY_GAP_SECONDS = .35;
const OBSERVATION_GAP_SECONDS = .50;
const START_MOTION = .35;
const START_DISPLACEMENT = .03;
const END_MOTION = .15;
const END_JITTER = .03;
const QUIET_DRIFT = .055;
const ACTIVE_Y = .85;
const ACTIVE_X = 1.8;
const LOWER_EDGE = .80;
const DESCENT_SECONDS = .80;
const DESCENT_DISTANCE = .24;
const CSL_RECOVERY_SECONDS = { gap: 1.15, framing: 1.10, tracking: 1.20 };
const MIN_SALVAGE_ACTION_SECONDS = .45;
const MAX_ACTION_FRAME_SECONDS = .12;

const elapsed = (now, then, seconds) => now - then >= seconds - 1e-9;
const result = (status, event = null, reason) => ({ status, event, ...(reason && { reason }) });

function inFrame(point) {
  return point && Number.isFinite(point.x) && Number.isFinite(point.y)
    && point.x >= 0 && point.x <= 1 && point.y >= 0 && point.y <= 1;
}

function visible(point) {
  return inFrame(point) && (point.visibility ?? 1) >= .35;
}

function shoulders(pose, aspectRatio, previousFraming, recording, relaxed, squareFraming) {
  const left = pose?.[11];
  const right = pose?.[12];
  if (!visible(left) || !visible(right)) return { framing: 'find-body' };
  const x = (left.x + right.x) / 2;
  const y = (left.y + right.y) / 2;
  const width = Math.hypot(left.x - right.x, left.y - right.y);
  const maxWidth = relaxed ? .56 : previousFraming === 'farther' ? .46 : .52;
  const nose = pose[0];
  const seenNose = squareFraming
    ? nose && Number.isFinite(nose.x) && Number.isFinite(nose.y) && (nose.visibility ?? 1) >= .35
    : visible(nose);
  if (width > maxWidth || (seenNose && (!inFrame(nose) || nose.y < (relaxed ? .11 : .14)))) return { framing: 'farther' };
  const centerTolerance = relaxed ? .21 : previousFraming === 'center' ? .12 : .17;
  if (Math.abs(x - .5) > centerTolerance) return { framing: 'center' };
  const minimumWidth = relaxed ? .16 : recording ? .175 : previousFraming === 'closer' ? .24 : .19;
  if (width < minimumWidth) return { framing: 'closer' };
  const scale = Math.hypot((left.x - right.x) * aspectRatio, left.y - right.y);
  return { framing: 'ready', x: x * aspectRatio, y, scale };
}

function captureObservation(pose, hands, body, aspectRatio) {
  const normalize = point => ({ x: (point.x * aspectRatio - body.x) / body.scale,
    y: (point.y - body.y) / body.scale, frameY: point.y });
  const canLocateWrist = point => point && Number.isFinite(point.x) && Number.isFinite(point.y)
    && point.x >= 0 && point.x <= 1 && point.y >= 0 && point.y <= 1.10;
  // MediaPipe Tasks hand landmarks carry no meaningful visibility value.
  const tracked = hands.slice(0, 2).filter(hand => hand?.length === 21 && hand.every(inFrame))
    .map(hand => hand.map(normalize));
  const handWrists = hands.slice(0, 2).map(hand => hand?.[0]).filter(canLocateWrist).map(normalize);
  const poseWrists = [pose[15], pose[16]]
    .filter(point => canLocateWrist(point) && (point.visibility ?? 1) >= .35).map(normalize);
  const active = tracked.some(([wrist]) => wrist.y <= ACTIVE_Y && Math.abs(wrist.x) <= ACTIVE_X);
  const raisedWrists = [...handWrists, ...poseWrists].filter(wrist => wrist.y <= ACTIVE_Y);
  const raisedAboveExit = raisedWrists.some(wrist => wrist.frameY < LOWER_EDGE);
  const clearlyRaised = wrist => wrist.frameY < LOWER_EDGE - .05 && wrist.y < ACTIVE_Y - .12;
  const highHand = handWrists.some(clearlyRaised);
  const highPose = poseWrists.some(clearlyRaised);
  const resting = !raisedWrists.length && (tracked.length > 0 || poseWrists.length === 2);
  return { tracked, active, resting, raisedAboveExit, highHand, highPose, handWrists, poseWrists };
}

function distance(first, second) {
  return Math.hypot(first.x - second.x, first.y - second.y);
}

// Match at most two wrists without using a detector's shifting array order.
function matchPrevious(previous, current, wrist) {
  if (!previous.length || !current.length) return [];
  const cost = (before, after) => distance(wrist(before), wrist(after));
  if (current.length === 1) {
    return [previous.length === 2 && cost(previous[1], current[0]) < cost(previous[0], current[0])
      ? previous[1] : previous[0]];
  }
  if (previous.length === 1) {
    return cost(previous[0], current[0]) <= cost(previous[0], current[1])
      ? [previous[0], null] : [null, previous[0]];
  }
  return cost(previous[0], current[0]) + cost(previous[1], current[1])
    <= cost(previous[0], current[1]) + cost(previous[1], current[0]) ? previous : [previous[1], previous[0]];
}

function handDisplacement(previous, current) {
  const matches = matchPrevious(previous, current, hand => hand[0]);
  return Math.max(0, ...current.map((hand, index) => {
    const other = matches[index];
    if (!other) return 0;
    return hand.reduce((sum, point, landmark) => sum + distance(point, other[landmark]), 0) / hand.length;
  }));
}

function wristPaths(previous, current, timestamp) {
  const positions = current.map(wrist => ({ wrist }));
  const matches = matchPrevious(previous, positions, entry => entry.wrist);
  return positions.map(({ wrist }, index) => {
    const preceding = matches[index];
    const continuous = preceding && Math.abs(preceding.wrist.x - wrist.x) < .55;
    const trail = continuous ? preceding.trail.filter(point => timestamp - point.timestamp <= DESCENT_SECONDS) : [];
    trail.push({ timestamp, y: wrist.y });
    const highY = Math.min(...trail.map(point => point.y));
    const descended = wrist.frameY >= LOWER_EDGE && wrist.y >= ACTIVE_Y - .07
      && highY <= ACTIVE_Y + .35 && wrist.y - highY >= DESCENT_DISTANCE;
    return { wrist, trail, descended };
  });
}

export class PracticeCaptureGate {
  constructor({ course = 'csl', longSentence = false, reference = [],
    maxSeconds = course === 'csl' && longSentence ? 11 : 8 } = {}) {
    this.maxSeconds = maxSeconds;
    this.cslRecovery = course === 'csl';
    this.restSeconds = course === 'libras' ? .45 : longSentence ? 1.15 : REST_SECONDS;
    this.confirmedRestSeconds = longSentence ? 1 : CONFIRMED_REST_SECONDS;
    this.reference = reference;
    this.holdSeconds = 1.10;
    this.trackingGapSeconds = course === 'libras' ? .80 : longSentence ? 1.0 : .90;
    this.reset();
  }

  reset() {
    this.framing = 'find-body';
    this.frameTime = null;
    this.clearMotionHistory();
    this.settle = null;
    this.armed = false;
    this.started = null;
    this.confirmed = false;
    this.onsetMotion = false;
    this.actionFrames = 0;
    this.actionSeconds = 0;
    this.recovery = null;
    this.loss = null;
    this.done = false;
    this.lastResult = result('find-body');
  }

  // timestamp is seconds on one monotonically increasing camera media timeline.
  // pose and hands are only used to choose when to record, never for sign output.
  observe({ timestamp, pose, hands = [], aspectRatio = 1, segmentEnd, cameraCrop }) {
    if (this.done) return result('complete');
    if (!Number.isFinite(timestamp) || (this.frameTime !== null && timestamp <= this.frameTime)) {
      return result(this.lastResult.status);
    }
    const squareFraming = this.cslRecovery && Boolean(cameraCrop);
    if (squareFraming) {
      const { x, y, side, sourceWidth, sourceHeight } = cameraCrop;
      // Keep points outside the square outside, so they cannot count as tracked hands.
      const project = point => point && { ...point,
        x: (point.x * sourceWidth - x) / side, y: (point.y * sourceHeight - y) / side };
      pose = pose?.map(project);
      hands = hands.map(hand => hand?.map(project));
      aspectRatio = 1;
    }
    this.lastResult = this.advance(timestamp, pose, hands, aspectRatio, segmentEnd, squareFraming);
    return this.lastResult;
  }

  advance(timestamp, pose, hands, aspectRatio, segmentEnd, squareFraming) {
    const duration = this.frameTime === null ? 0 : timestamp - this.frameTime;
    const mediaGap = duration > OBSERVATION_GAP_SECONDS;
    if (mediaGap && this.started !== null) {
      if (!this.cslRecovery) {
        this.frameTime = timestamp;
        return this.interrupt('gap');
      }
      const since = this.recovery?.since ?? this.frameTime;
      this.recovery = { since, reason: 'gap' };
      this.clearMotionHistory();
    } else if (mediaGap) this.reset();
    this.frameTime = timestamp;
    if (this.recovery && this.recoveryExpired(timestamp)) return this.interrupt(this.recovery.reason);
    if (!Number.isFinite(aspectRatio) || aspectRatio <= 0) aspectRatio = 1;
    const recording = this.started !== null;
    const body = shoulders(pose, aspectRatio, this.framing, recording, this.cslRecovery && recording, squareFraming);
    this.framing = body.framing;
    if (body.framing !== 'ready') {
      this.previousHands = [];
      this.motionCandidate = null;
      this.handPaths = this.posePaths = [];
      this.lowered = false;
      this.raisedReturnFrames = 0;
      if (this.started !== null) return this.captureGap(timestamp, 'framing');
      if (this.armed) {
        this.loss ??= timestamp;
        if (!elapsed(timestamp, this.loss, QUALITY_GAP_SECONDS)) return result('ready');
      }
      this.settle = null;
      this.armed = false;
      return result(body.framing);
    }

    const { tracked, active, resting, raisedAboveExit, highHand, highPose, handWrists, poseWrists } =
      captureObservation(pose, hands, body, aspectRatio);
    const raised = active && !this.previousActive;
    const newlyRaised = raised && !this.previousRaised;
    const previousHands = this.previousHands;
    const displacement = handDisplacement(previousHands, tracked);
    const motion = duration > 0 ? displacement / duration : 0;
    this.previousHands = tracked;
    this.previousActive = active;
    this.previousRaised = raisedAboveExit;
    this.handPaths = wristPaths(this.handPaths, handWrists, timestamp);
    this.posePaths = wristPaths(this.posePaths, poseWrists, timestamp);

    if (this.started === null) {
      this.loss = null;
      if (!this.armed) return this.waitForFraming(timestamp, body, motion);
      // Keep the first raised-hand frame as a provisional start. In-place
      // motion needs a second observation before it can start the recorder.
      const sustained = active && this.motionCandidate
        && handDisplacement(this.motionCandidate, tracked) >= START_DISPLACEMENT;
      if (!newlyRaised && !sustained) {
        this.motionCandidate = !this.motionCandidate && active && motion >= START_MOTION && displacement >= START_DISPLACEMENT
          ? previousHands : null;
        return result('ready');
      }
      this.motionCandidate = null;
      this.started = timestamp;
      this.onsetMotion = Boolean(sustained) || displacement >= START_DISPLACEMENT;
      this.actionSeconds = 0;
      this.actionFrames = 1;
      this.lastActionAt = timestamp;
      return result('recording', 'start');
    }

    if (this.cslRecovery && active) {
      if (this.lastActionAt !== null) this.actionSeconds += Math.min(timestamp - this.lastActionAt, MAX_ACTION_FRAME_SECONDS);
      this.actionFrames++;
      this.lastActionAt = timestamp;
    } else this.lastActionAt = null;
    if (!this.confirmed) {
      this.onsetMotion ||= active && displacement >= START_DISPLACEMENT;
      const noOnsetMotion = this.cslRecovery && active && !this.onsetMotion
        && elapsed(timestamp, this.started, CSL_START_CONFIRM_SECONDS);
      if ((!active && motion < START_MOTION && (tracked.length || resting)) || noOnsetMotion) {
        this.started = this.quiet = this.loss = this.recovery = null;
        return result('ready', 'reset', 'false-start');
      }
      this.confirmed = elapsed(timestamp, this.started, START_SECONDS)
        && (!this.cslRecovery || (this.actionFrames >= 2 && this.onsetMotion));
    }
    // An absent wrist alone is ambiguous. Keep rest evidence only after a
    // continuous path lowered to the bottom with the upper body still in view.
    const high = highHand || highPose;
    const justLowered = !this.lowered && !high
      && [...this.handPaths, ...this.posePaths].some(path => path.descended);
    // A return into the signing space cancels the lower exit. A lone
    // implausible hand re-detection or pose jitter at the edge doesn't erase it.
    this.raisedReturnFrames = high ? this.raisedReturnFrames + 1 : 0;
    const returned = (highHand && highPose) || this.raisedReturnFrames >= 2;
    this.lowered = !returned && (this.lowered || justLowered);
    const restingOrLowered = resting || (this.lowered && !high);
    if (!tracked.length && !restingOrLowered) return this.captureGap(timestamp, 'tracking');
    this.loss = null;
    if (this.recovery) {
      // A usable frame can restore the recorder, but can't supply elapsed
      // movement or rest evidence for the missing observations before it.
      this.recovery = null;
      return mediaGap ? result('recovering', null, 'gap') : result('recording');
    }
    if (elapsed(timestamp, this.started, this.maxSeconds)) return this.complete('limit');
    // A visible return to rest gives the CSL recorder positive end evidence.
    const pause = restingOrLowered ? 'rest' : !this.cslRecovery && active ? 'hold' : null;
    if (displacement > Math.max(END_MOTION * duration, END_JITTER) || (raised && (!this.lowered || high))
      || justLowered || !pause) {
      this.quiet = null;
    } else if (this.quiet?.kind !== pause || handDisplacement(this.quiet.hands, tracked) > QUIET_DRIFT) {
      this.quiet = { kind: pause, since: timestamp, hands: tracked, visibleSince: null };
    }
    if (!this.confirmed || !elapsed(timestamp, this.started, MIN_ACTION_SECONDS) || this.quiet === null) {
      return result('recording');
    }
    if (elapsed(timestamp, this.quiet.since, pause === 'rest' ? this.restSeconds : this.holdSeconds)) {
      return this.complete(pause);
    }
    if (this.cslRecovery) {
      // Pose-only wrist estimates can outlast a hand leaving the frame.
      if (!resting || tracked.length !== 2 || !visible(pose[15]) || !visible(pose[16])) {
        this.quiet.visibleSince = null;
      } else if (this.quiet.visibleSince === null || duration > CONFIRMED_REST_MAX_FRAME_GAP + 1e-9) {
        this.quiet.visibleSince = timestamp;
      }
      if (this.modelConfirmsRest(timestamp, segmentEnd)) return this.complete('slrt-rest');
    }
    return result('finishing');
  }

  modelConfirmsRest(timestamp, segmentEnd) {
    const restSince = this.quiet.visibleSince;
    return restSince !== null && elapsed(timestamp, restSince, this.confirmedRestSeconds)
      && Number.isFinite(segmentEnd?.time) && segmentEnd.time >= restSince && segmentEnd.time <= timestamp
      && this.reference.length > 0 && Array.isArray(segmentEnd.glosses) && this.reference.length === segmentEnd.glosses.length
      && this.reference.every((gloss, index) => segmentEnd.glosses[index] === gloss);
  }

  waitForFraming(timestamp, body, motion) {
    const anchor = this.settle;
    if (!anchor || motion > START_MOTION || Math.hypot(body.x - anchor.x, body.y - anchor.y) > anchor.scale * .15
        || Math.abs(body.scale - anchor.scale) > anchor.scale * .12) {
      this.settle = { timestamp, ...body };
      return result('hold');
    }
    if (!elapsed(timestamp, anchor.timestamp, SETTLE_SECONDS)) return result('hold');
    this.armed = true;
    return result('ready', 'armed');
  }

  captureGap(timestamp, reason) {
    if (this.cslRecovery) {
      this.clearMotionHistory();
      this.recovery = { since: this.recovery?.since ?? timestamp, reason };
      if (this.recoveryExpired(timestamp)) return this.interrupt(reason);
      return result('recovering', null, reason);
    }
    this.quiet = null;
    this.loss ??= timestamp;
    const seconds = reason === 'tracking' && this.confirmed ? this.trackingGapSeconds : QUALITY_GAP_SECONDS;
    if (!elapsed(timestamp, this.loss, seconds) && !elapsed(timestamp, this.started, this.maxSeconds)) {
      return result('recording');
    }
    return this.interrupt(reason);
  }

  clearMotionHistory() {
    this.previousHands = [];
    this.previousActive = false;
    this.previousRaised = false;
    this.motionCandidate = null;
    this.handPaths = [];
    this.posePaths = [];
    this.lowered = false;
    this.raisedReturnFrames = 0;
    this.quiet = null;
    this.lastActionAt = null;
  }

  recoveryExpired(timestamp) {
    return elapsed(timestamp, this.recovery.since, CSL_RECOVERY_SECONDS[this.recovery.reason])
      || elapsed(timestamp, this.started, this.maxSeconds);
  }

  // Also used by the UI if camera frames stop arriving entirely. A confirmed
  // prefix can be reviewed after an interruption; a wake alone isn't a take.
  interrupt(reason = 'gap') {
    if (this.done) return result('complete');
    if (this.cslRecovery && this.confirmed && elapsed(this.actionSeconds, 0, MIN_SALVAGE_ACTION_SECONDS)) {
      return this.complete(`${reason}-limit`);
    }
    const frameTime = this.frameTime;
    this.reset();
    this.frameTime = frameTime;
    return result('interrupted', 'reset', reason);
  }

  complete(reason) {
    this.done = true;
    return result('complete', 'finish', reason);
  }
}
