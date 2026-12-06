import assert from 'node:assert/strict';
import test from 'node:test';
import {createUpwardAxisEvaluator, getPointsThroughTime} from './chart-coordinates';
import {createTemporalChartStateEvaluator} from './temporal-chart-state';
import {
  getCanonicalFrameForTimestamp,
  getCanonicalTemporalPosition,
  getDataTimelineFrameCount,
  getLineRevealFrameCount,
  getTemporalDomain,
  toDisplayTime,
  toSourceTime,
} from './temporal-progress';

const start = '2026-07-01T00:00:00Z';
const bottom = '2026-07-12T00:00:00Z';
const end = '2026-08-01T00:00:00Z';
const domain = getTemporalDomain([start, end])!;

test('compressed time maps exact observations and intervening research events on the same clock', () => {
  const observed = [
    '2025-12-31T14:30:00Z', '2025-12-31T14:35:00Z',
    '2026-01-02T14:30:00Z', '2026-01-05T14:30:00Z',
  ];
  const source = observed.map(Date.parse);
  const axis = {source, display: source.map((_, index) => source[0]! + index * 300_000)};
  const domain = {start: source[0]!, end: source[3]!};
  const series = observed.map((timestamp, index) => ({
    timestamp, values: [{category: 'Alpha', value: 10 + index}],
  }));
  const evaluator = createTemporalChartStateEvaluator(series, 30, 91, axis);
  assert.equal(evaluator.evaluate(60).currentTime, source[2]);
  assert.equal(evaluator.evaluate(60).targetValues[0]!.value, 12);
  assert.equal(getCanonicalTemporalPosition(domain, 60, 91, axis).timestamp, source[2]);
  assert.equal(getCanonicalFrameForTimestamp(domain, source[2]!, 91, axis), 60);
  const event = Date.parse('2026-01-01T14:30:00Z');
  assert.ok(Math.abs(toSourceTime(toDisplayTime(event, axis), axis) - event) < 0.1);
  assert.ok(getCanonicalFrameForTimestamp(domain, event, 91, axis) > 30);
  assert.ok(getCanonicalFrameForTimestamp(domain, event, 91, axis) < 60);
  assert.equal(evaluator.evaluate(900).currentTime, source[3]);
});

test('maps the same source timestamp to one proportional frame for line, bar, pie, and donut', () => {
  const expectedProgress = (Date.parse(bottom) - Date.parse(start)) / (Date.parse(end) - Date.parse(start));

  for (const chartType of ['line', 'vertical_bar', 'pie', 'donut']) {
    const frame = getCanonicalFrameForTimestamp(domain, Date.parse(bottom), 1_800);
    const position = getCanonicalTemporalPosition(domain, frame, 1_800);
    assert.ok(Math.abs(position.progress - expectedProgress) < 0.000001, chartType);
    assert.equal(position.timestamp, Date.parse(bottom), chartType);
  }
});

test('line reveal uses all but one second, independent of highlight tails and FPS', () => {
  for (const seconds of [1, 3, 15, 30, 45, 60, 90, 12.25]) {
    for (const fps of [24, 25, 30, 60]) {
      const count = getLineRevealFrameCount(fps, seconds);
      const revealTime = (count - 1) / fps;
      assert.ok(Math.abs(revealTime - (seconds - Math.min(1, seconds * 0.1))) <= 1 / fps);
      assert.equal(getCanonicalTemporalPosition(domain, count - 1, count).timestamp, domain.end);
      assert.equal(getCanonicalTemporalPosition(domain, Math.round(seconds * fps) - 1, count).progress, 1);
      assert.ok(getCanonicalTemporalPosition(domain, (count - 1) * 0.95, count).timestamp < domain.end);
      const eventFrame = getCanonicalFrameForTimestamp(domain, Date.parse(bottom), count);
      assert.equal(getCanonicalTemporalPosition(domain, eventFrame, count).timestamp, Date.parse(bottom));
    }
  }
  assert.equal(getLineRevealFrameCount(30, 60) - 1, 59 * 30);
});

test('revealed values and upward axis sample exactly the highlight timestamp on the line clock', () => {
  const points = [
    {timestamp: start, value: 10},
    {timestamp: bottom, value: 30},
    {timestamp: end, value: 20},
  ];
  const axis = createUpwardAxisEvaluator([points]);
  for (const duration of [15, 30, 45, 60, 90]) {
    const frames = getLineRevealFrameCount(30, duration);
    const frame = getCanonicalFrameForTimestamp(domain, Date.parse(bottom), frames);
    const now = getCanonicalTemporalPosition(domain, frame, frames).timestamp;
    assert.equal(now, Date.parse(bottom));
    assert.equal(getPointsThroughTime(points, now).at(-1)!.value, 30);
    assert.equal(axis.evaluate(now).maximum, 30 + axis.scale.padding);
    const final = getCanonicalTemporalPosition(domain, frames - 1, frames).timestamp;
    assert.equal(getPointsThroughTime(points, final).at(-1)!.value, 20);
    assert.equal(axis.evaluate(final).maximum, 30 + axis.scale.padding);
  }
});

test('preserves proportional chronology for 15, 30, and 60 second exports', () => {
  for (const seconds of [15, 30, 60]) {
    const frames = getDataTimelineFrameCount(30, seconds, null);
    const frame = getCanonicalFrameForTimestamp(domain, Date.parse(bottom), frames);
    const position = getCanonicalTemporalPosition(domain, frame, frames);
    assert.equal(position.timestamp, Date.parse(bottom));
  }
});

test('uses the same canonical data clock when a highlight begins or ends', () => {
  const frames = getDataTimelineFrameCount(30, 60, null);
  const startFrame = getCanonicalFrameForTimestamp(domain, Date.parse(bottom), frames);
  const endFrame = getCanonicalFrameForTimestamp(domain, Date.parse('2026-07-18T00:00:00Z'), frames);

  assert.ok(startFrame < endFrame);
  assert.equal(getCanonicalTemporalPosition(domain, startFrame, frames).timestamp, Date.parse(bottom));
  assert.equal(getCanonicalTemporalPosition(domain, endFrame, frames).timestamp, Date.parse('2026-07-18T00:00:00Z'));
});
