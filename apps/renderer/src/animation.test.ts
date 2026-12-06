import assert from 'node:assert/strict';
import test from 'node:test';

import {
  getAnimationTiming,
  evaluateTimelineAtTime,
  getFrameProgress,
  getAnimatedTimelineState,
  getHighlightZoneProgress,
  getMarkerProgress,
  getTimelineCurrentTime,
  getTimelineSegment,
} from './animation';

test('fractional video duration rounds once to a deterministic whole frame count', () => {
  assert.equal(getAnimationTiming(30, 12.25).durationInFrames, 368);
  assert.equal(getAnimationTiming(24, 12.25).durationInFrames, 294);
});

const assertApproximatelyEqual = (actual: number, expected: number): void => {
  assert.ok(Math.abs(actual - expected) < 0.000001, `${actual} is not approximately ${expected}`);
};

test('derives animation frames from the supplied FPS and duration', () => {
  const timing = getAnimationTiming(24, 10);

  assert.equal(timing.durationInFrames, 240);
  assert.equal(timing.lineStartFrame, 24);
  assertApproximatelyEqual(timing.lineEndFrame, 163.2);
  assertApproximatelyEqual(timing.changeStartFrame, 187.2);
  assertApproximatelyEqual(timing.changeEndFrame, 225.6);
});

test('interpolates and clamps frame progress deterministically', () => {
  assert.equal(getFrameProgress(0, 10, 30), 0);
  assert.equal(getFrameProgress(20, 10, 30), 0.5);
  assert.equal(getFrameProgress(40, 10, 30), 1);
});

test('reveals markers only after their line position is visible', () => {
  assert.equal(getMarkerProgress(0.5, 0.5), 0);
  assertApproximatelyEqual(getMarkerProgress(0.56, 0.5), 0.5);
  assert.equal(getMarkerProgress(0.7, 0.5), 1);
});

test('reveals a highlight zone only after its full range is visible', () => {
  assert.equal(getHighlightZoneProgress(0.5, 0.5), 0);
  assert.equal(getHighlightZoneProgress(0.7, 0.5), 1);
});

test('starts the category timeline at its first observed state', () => {
  assert.deepEqual(getTimelineSegment(0, 0, 210, 3), {
    fromIndex: 0,
    toIndex: 0,
    progress: 0,
  });
});

test('moves continuously through internal category timeline boundaries', () => {
  const beforeBoundary = getTimelineSegment(104, 0, 210, 3);
  const atBoundary = getTimelineSegment(105, 0, 210, 3);
  const afterBoundary = getTimelineSegment(106, 0, 210, 3);

  assert.equal(beforeBoundary.fromIndex, 0);
  assert.equal(beforeBoundary.toIndex, 1);
  assertApproximatelyEqual(beforeBoundary.progress, 208 / 210);
  assert.deepEqual(atBoundary, {fromIndex: 1, toIndex: 2, progress: 0});
  assert.equal(afterBoundary.fromIndex, 1);
  assert.equal(afterBoundary.toIndex, 2);
  assertApproximatelyEqual(afterBoundary.progress, 2 / 210);
});

test('uses one interpolated timeline value array for chart geometry and labels', () => {
  const timeline = [
    {timestamp: '2026-01-01T00:00:00Z', values: [{category: 'A', value: 10}]},
    {timestamp: '2026-01-02T00:00:00Z', values: [{category: 'A', value: 30}]},
    {timestamp: '2026-01-03T00:00:00Z', values: [{category: 'A', value: 50}]},
  ];
  const beforeBoundary = getAnimatedTimelineState(timeline, [], 104, 211);
  const atBoundary = getAnimatedTimelineState(timeline, [], 105, 211);
  const afterBoundary = getAnimatedTimelineState(timeline, [], 106, 211);

  assertApproximatelyEqual(beforeBoundary.values[0]!.value, 10 + 20 * (208 / 210));
  assert.equal(atBoundary.values[0]!.value, 30);
  assertApproximatelyEqual(afterBoundary.values[0]!.value, 30 + 20 * (2 / 210));
  assert.equal(atBoundary.timestamp, '2026-01-02T00:00:00.000Z');
});

test('holds only the final category state at the end of the video', () => {
  assert.deepEqual(getTimelineSegment(210, 0, 210, 3), {
    fromIndex: 2,
    toIndex: 2,
    progress: 1,
  });
});

test('evaluates irregular category observations by real time rather than array index', () => {
  const timeline = [
    {timestamp: '2026-01-01T00:00:00Z', values: [{category: 'A', value: 10}, {category: 'B', value: 20}]},
    {timestamp: '2026-01-02T00:00:00Z', values: [{category: 'A', value: 20}, {category: 'B', value: 22}]},
    {timestamp: '2026-01-11T00:00:00Z', values: [{category: 'A', value: 40}, {category: 'B', value: 40}]},
  ];
  const currentTime = getTimelineCurrentTime(timeline, 50, 101);
  const evaluated = evaluateTimelineAtTime(timeline, currentTime, 'linear');

  assert.equal(evaluated.timestamp, '2026-01-06T00:00:00.000Z');
  assertApproximatelyEqual(evaluated.values[0]!.value, 20 + 20 * (4 / 9));
  assertApproximatelyEqual(evaluated.values[1]!.value, 22 + 18 * (4 / 9));
});

test('holds unusually long gaps before a bounded final transition', () => {
  const timeline = [
    {timestamp: '2026-01-01T00:00:00Z', values: [{category: 'A', value: 10}]},
    {timestamp: '2026-01-02T00:00:00Z', values: [{category: 'A', value: 20}]},
    {timestamp: '2026-01-03T00:00:00Z', values: [{category: 'A', value: 30}]},
    {timestamp: '2026-01-23T00:00:00Z', values: [{category: 'A', value: 50}]},
  ];
  const held = evaluateTimelineAtTime(timeline, Date.parse('2026-01-10T00:00:00Z'), 'hold_then_ease');
  const transitioning = evaluateTimelineAtTime(timeline, Date.parse('2026-01-22T00:00:00Z'), 'hold_then_ease');

  assert.equal(held.values[0]!.value, 30);
  assert.equal(transitioning.values[0]!.value, 40);
  assert.equal(evaluateTimelineAtTime(timeline, Date.parse('2026-01-23T00:00:00Z'), 'hold_then_ease').values[0]!.value, 50);
});
