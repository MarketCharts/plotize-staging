import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {parseVideoInput} from './video-input';
import {getPointsThroughTime} from './chart-coordinates';
import {createTemporalChartStateEvaluator, evaluateTemporalChartState, getBarSlotPosition, getPresentationSmoothingFrameCount, getRankTransitionFrameCount, selectTopRankedValues} from './temporal-chart-state';
import {createTimelineSampler, evaluateTimelineAtTime} from './animation';

const approximatelyEqual = (actual: number, expected: number): void => {
  assert.ok(Math.abs(actual - expected) < 0.000001, `${actual} is not approximately ${expected}`);
};

test('compiled sampling matches reference sampling without rereading all timestamps', () => {
  let timestampReads = 0;
  const timeline = Array.from({length: 1000}, (_, index) => ({
    get timestamp() { timestampReads += 1; return new Date(index * 100000 + index ** 2).toISOString(); },
    values: [{category: 'alpha', value: Math.sin(index)}],
  }));
  const sample = createTimelineSampler(timeline);
  const afterCompile = timestampReads;
  for (const timestamp of [150000, 258923, 4888621, 892268]) {
    const result = sample(timestamp);
    assert.equal(timestampReads, afterCompile);
    assert.deepEqual(result, evaluateTimelineAtTime(timeline, timestamp));
    timestampReads = afterCompile;
  }
});

test('bounded sample caching preserves output across eviction, seeks, and caller edits', () => {
  const timeline = Array.from({length: 1000}, (_, index) => ({
    timestamp: new Date(index * 10000 + index ** 2).toISOString(),
    values: [{category: 'alpha', value: Math.sin(index)}, {category: 'beta', value: Math.cos(index)}],
  }));
  const evaluator = createTemporalChartStateEvaluator(timeline, 30, 1800);
  const expected = evaluator.evaluate(37);
  for (let frame = 0; frame < 1800; frame += 7) evaluator.evaluate(frame);
  assert.deepEqual(evaluator.evaluate(37), expected);
  evaluator.evaluate(37).targetValues[0]!.value = 100000;
  assert.deepEqual(evaluator.evaluate(37), expected);
  assert.deepEqual(evaluator.evaluate(0), createTemporalChartStateEvaluator(timeline, 30, 1800).evaluate(0));
});

test('vertical and horizontal race slots remain in bounds when categories enter Top-N', () => {
  assert.equal(getBarSlotPosition(4.8, 3), 2);
  assert.equal(getBarSlotPosition(-0.1, 3), 0);
  assert.equal(getBarSlotPosition(1.4, 3), 1.4);
});

const polymarketFixture = parseVideoInput(JSON.parse(readFileSync(
  fileURLToPath(new URL('../examples/polymarket-temporal-transition.json', import.meta.url)),
  'utf8',
)));

test('samples a compressed Polymarket update at its real canonical timestamp', () => {
  const timeline = polymarketFixture.chart_spec!.category_timeline;
  const state = createTemporalChartStateEvaluator(timeline, 30, 90).evaluate(8);
  const alpha = state.targetValues.find((value) => value.category === 'Alpha')!;
  const lineAlpha = getPointsThroughTime([
    {timestamp: '2026-01-01T00:00:00Z', value: 0.4},
    {timestamp: '2026-01-01T00:01:00Z', value: 0.2},
  ], state.currentTime!);

  assert.equal(state.timestamp, '2026-01-03T18:52:35.056Z');
  approximatelyEqual(alpha.value, 0.2);
  assert.equal(lineAlpha.at(-1)?.value, alpha.value);
  assert.equal(state.traces.Alpha!.previousTimestamp, '2026-01-01T00:01:00Z');
  assert.equal(state.traces.Alpha!.nextTimestamp, '2026-02-01T00:00:00Z');
  assert.equal(state.traces.Alpha!.globalProgress, 8 / 89);
});

test('uses one timestamp-evaluated state for bar, pie, and donut geometry', () => {
  const timeline = polymarketFixture.chart_spec!.category_timeline;
  const state = evaluateTemporalChartState(timeline, 30, 90, 8);
  const alpha = state.targetValues.find((value) => value.category === 'Alpha')!;
  const beta = state.targetValues.find((value) => value.category === 'Beta')!;
  const total = alpha.value + beta.value;

  assert.equal(state.timestamp, '2026-01-03T18:52:35.056Z');
  approximatelyEqual(alpha.value, 0.2);
  approximatelyEqual(beta.value, 0.6 + 0.2 * (state.traces.Beta!.interpolationRatio));
  approximatelyEqual(alpha.value / total, 0.2 / total);
  assert.equal(state.rankedValues[0]!.category, 'Beta');
  approximatelyEqual(state.traces.Alpha!.renderedValue, state.values.find((value) => value.category === 'Alpha')!.value);
  approximatelyEqual(state.traces.Beta!.renderedValue, state.values.find((value) => value.category === 'Beta')!.value);
});

test('keeps irregular source timestamps aligned without using row positions', () => {
  const timeline = [
    {timestamp: '2026-01-01T00:00:00Z', values: [{category: 'A', value: 10}, {category: 'B', value: 20}]},
    {timestamp: '2026-01-02T00:00:00Z', values: [{category: 'A', value: 20}, {category: 'B', value: 22}]},
    {timestamp: '2026-01-11T00:00:00Z', values: [{category: 'A', value: 40}, {category: 'B', value: 40}]},
  ];
  const state = evaluateTemporalChartState(timeline, 30, 101, 50);

  assert.equal(state.timestamp, '2026-01-06T00:00:00.000Z');
  approximatelyEqual(state.targetValues[0]!.value, 20 + 20 * (4 / 9));
  approximatelyEqual(state.targetValues[1]!.value, 22 + 18 * (4 / 9));
  assert.equal(state.traces.A!.lowerIndex, 1);
  assert.equal(state.traces.A!.upperIndex, 2);
});

test('uses the exact verified final category state at the final data frame', () => {
  const timeline = polymarketFixture.chart_spec!.category_timeline;
  const state = evaluateTemporalChartState(timeline, 30, 90, 89);

  assert.equal(state.timestamp, '2026-02-01T00:00:00.000Z');
  assert.deepEqual(state.targetValues, [
    {category: 'Beta', value: 0.8},
    {category: 'Alpha', value: 0.2},
  ]);
});

test('applies only a short presentation smoothing window after canonical target sampling', () => {
  const timeline = polymarketFixture.chart_spec!.category_timeline;
  const state = evaluateTemporalChartState(timeline, 30, 90, 1);
  const alphaTarget = state.targetValues.find((value) => value.category === 'Alpha')!;
  const alphaGeometry = state.values.find((value) => value.category === 'Alpha')!;

  approximatelyEqual(alphaTarget.value, 0.2);
  assert.ok(alphaGeometry.value > 0.2 && alphaGeometry.value < 0.4);
  assert.equal(state.traces.Alpha!.smoothingFrames, getPresentationSmoothingFrameCount(30));
  approximatelyEqual(evaluateTemporalChartState(timeline, 30, 90, 20).values.find((value) => value.category === 'Alpha')!.value, 0.2);
});

test('keeps category ranking tied to canonical targets instead of smoothed geometry', () => {
  const timeline = [
    {timestamp: '2026-01-01T00:00:00Z', values: [{category: 'A', value: 20}, {category: 'B', value: 19}]},
    {timestamp: '2026-01-01T00:01:00Z', values: [{category: 'A', value: 18}, {category: 'B', value: 21}]},
  ];
  const state = evaluateTemporalChartState(timeline, 30, 90, 89);

  assert.equal(state.rankedValues.find((value) => value.category === 'B')!.targetRankPosition, 0);
  assert.equal(state.targetValues.find((value) => value.category === 'B')!.value, 21);
});

test('bar race shows exactly top N and allows an overtaking category to enter', () => {
  const timeline = [
    {timestamp: '2026-01-01T00:00:00Z', values: [{category: 'A', value: 30}, {category: 'B', value: 20}, {category: 'C', value: 10}]},
    {timestamp: '2026-01-01T00:01:00Z', values: [{category: 'A', value: 30}, {category: 'B', value: 20}, {category: 'C', value: 40}]},
  ];
  const before = evaluateTemporalChartState(timeline, 30, 61, 0);
  const after = evaluateTemporalChartState(timeline, 30, 61, 60);

  assert.deepEqual(selectTopRankedValues(before.rankedValues, 2).map((item) => item.category), ['A', 'B']);
  assert.deepEqual(selectTopRankedValues(after.rankedValues, 2).map((item) => item.category), ['C', 'A']);
  assert.ok(after.rankedValues.find((item) => item.category === 'C')!.rankPosition < 2);
});

test('bar race overtakes use a slower continuous visual rank transition', () => {
  const timeline = [
    {timestamp: '2026-01-01T00:00:00Z', values: [{category: 'A', value: 30}, {category: 'B', value: 20}]},
    {timestamp: '2026-01-01T00:01:00Z', values: [{category: 'A', value: 10}, {category: 'B', value: 40}]},
  ];
  const states = Array.from({length: 61}, (_, frame) => evaluateTemporalChartState(timeline, 30, 61, frame));
  const aRanks = states.map((state) => state.rankedValues.find((item) => item.category === 'A')!.rankPosition);
  const transitionFrames = aRanks.filter((rank) => rank > 0.001 && rank < 0.999);

  assert.ok(getRankTransitionFrameCount(30) > getPresentationSmoothingFrameCount(30));
  assert.ok(transitionFrames.length >= 10);
  assert.ok(aRanks.every((rank, index) => index === 0 || Math.abs(rank - aRanks[index - 1]!) < 0.2));
  assert.equal(states[30]!.timestamp, '2026-01-01T00:00:30.000Z');
  approximatelyEqual(states[30]!.targetValues.find((item) => item.category === 'A')!.value, 20);
  assert.deepEqual(states[30]!.rankedValues.map((item) => item.category), ['A', 'B']);
});

test('keeps every pie or donut presentation frame finite, non-negative, and total-consistent', () => {
  const timeline = polymarketFixture.chart_spec!.category_timeline;

  for (let frame = 0; frame < 90; frame += 1) {
    const state = evaluateTemporalChartState(timeline, 30, 90, frame);
    const total = state.values.reduce((sum, value) => sum + value.value, 0);
    assert.ok(state.values.every((value) => Number.isFinite(value.value) && value.value >= 0));
    assert.ok(Number.isFinite(total) && total > 0);
  }
});
