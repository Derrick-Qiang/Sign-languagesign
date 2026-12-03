import assert from 'node:assert/strict';
import test from 'node:test';
import { alignCslPractice } from '../prototypes/learning/frontend/csl-practice-alignment.mjs';

function align(reference, ...tokens) {
  const words = tokens.map((text, index) => Object.freeze({ text, start: tokens.length - index }));
  return alignCslPractice(Object.freeze(reference), Object.freeze(words));
}

function target(status, wordIndex = null) {
  return { status, wordIndex };
}

function word(status, referenceIndex = null) {
  return { status, referenceIndex };
}

test('matches identical sequences with repeated Gloss in the supplied order', () => {
  assert.deepEqual(align(['我', '去', '去', '买'], '我', '去', '去', '买'), {
    reference: [target('matched', 0), target('matched', 1), target('matched', 2), target('matched', 3)],
    words: [word('matched', 0), word('matched', 1), word('matched', 2), word('matched', 3)],
    complete: true,
  });
});

test('marks omitted targets and extra recognized words while preserving target and word indices', () => {
  assert.deepEqual(align(['我', '想', '睡觉'], '我', '今天', '睡觉'), {
    reference: [target('matched', 0), target('missing'), target('matched', 2)],
    words: [word('matched', 0), word('extra'), word('matched', 2)],
    complete: false,
  });
  assert.equal(align(['我', '睡觉'], '我', '今天', '睡觉').complete, false);
});

test('keeps reordered Gloss ambiguous when either choice reaches the same ordered length', () => {
  assert.deepEqual(align(['我', '好', '谢谢'], '好', '我', '谢谢'), {
    reference: [target('ambiguous'), target('ambiguous'), target('matched', 2)],
    words: [word('ambiguous'), word('ambiguous'), word('matched', 2)],
    complete: false,
  });
});

test('does not assign a single observation to an arbitrary repeat in the lesson', () => {
  assert.deepEqual(align(['我', '去', '去', '买'], '我', '去', '买'), {
    reference: [target('matched', 0), target('ambiguous'), target('ambiguous'), target('matched', 2)],
    words: [word('matched', 0), word('ambiguous'), word('matched', 3)],
    complete: false,
  });
});

test('does not label one of two equivalent recognized repeats as the extra', () => {
  assert.deepEqual(align(['我', '去', '买'], '我', '去', '去', '买'), {
    reference: [target('matched', 0), target('ambiguous'), target('matched', 3)],
    words: [word('matched', 0), word('ambiguous'), word('ambiguous'), word('matched', 2)],
    complete: false,
  });
});

test('keeps matches with no equivalent ordered alternative even if the token appears again', () => {
  assert.deepEqual(align(['我', '想'], '我', '想', '我'), {
    reference: [target('matched', 0), target('matched', 1)],
    words: [word('matched', 0), word('matched', 1), word('extra')],
    complete: false,
  });
});

test('handles no recognition and no reference without claiming a complete match', () => {
  assert.deepEqual(align(['我', '想']), {
    reference: [target('missing'), target('missing')], words: [], complete: false,
  });
  assert.deepEqual(align([], '我'), { reference: [], words: [word('extra')], complete: false });
  assert.deepEqual(align([]), { reference: [], words: [], complete: false });
});
