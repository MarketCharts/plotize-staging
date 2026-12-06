import assert from 'node:assert/strict';
import test from 'node:test';
import sample from '../examples/polymarket-temporal-transition.json';
import {createBarValueAxisEvaluator, isDynamicValueAxisEnabled, mapValueToY} from './chart-coordinates';
import {evaluateTemporalChartState, getBarPresentationValues, selectTopRankedValues} from './temporal-chart-state';
import {parseVideoInput} from './video-input';

const timestamp = (day: number) => new Date(Date.UTC(2026, 0, 1 + day)).toISOString();
const time = (day: number) => Date.parse(timestamp(day));
const timeline = [
  [0.4, 0.3, 0.2, 0.1],
  [0.3, 0.2, 0.9, 0.1],
  [0.2, 0.1, 0.4, 0.95],
  [0.1, 0.1, 0.2, 0.3],
].map((values, day) => ({timestamp: timestamp(day), values: values.map((value, index) => ({category: `Market ${index}`, value}))}));
const chart = parseVideoInput({...sample, chart_spec: {
  ...sample.chart_spec,
  data: {series_ids: ['a', 'b', 'c', 'd']},
  sort: 'none', top_n: null,
  bar_data: timeline.at(-1)!.values,
  category_timeline: timeline,
  axes: {...sample.chart_spec.axes, y_min: 0, y_max: 1},
}}).chart_spec!;
const fullDomain = {minimum: 0, maximum: 1};

for (const orientation of ['horizontal_bar', 'vertical_bar'] as const) {
  test(`${orientation} starts near the visible leader despite automatic probability bounds`, () => {
    const axis = createBarValueAxisEvaluator({...chart, chart_type: orientation}, true, fullDomain);
    const first = axis.evaluate(time(0));
    assert.equal(axis.dynamic, true);
    assert.ok(Math.abs(first.maximum - 0.44) < 1e-12);
    const proportion = orientation === 'horizontal_bar'
      ? 0.4 / first.maximum
      : 1 - mapValueToY(0.4, first, {x: 0, y: 0, width: 100, height: 1});
    assert.ok(proportion > 0.9 && proportion < 0.92);
    assert.ok(Math.abs(axis.evaluate(time(1)).maximum - first.maximum - 0.5) < 1e-12);
    assert.ok(Math.abs(axis.evaluate(time(2)).maximum - 0.99) < 1e-12);
    assert.equal(axis.evaluate(time(3)).maximum, axis.evaluate(time(2)).maximum);
    assert.ok(Math.abs(axis.scale.padding - 0.04) < 1e-12);
  });
}

test('race Top-N includes overtaking leaders without changing timestamp sampling or ranking', () => {
  const axis = createBarValueAxisEvaluator(chart, true, fullDomain);
  for (const frame of [0, 30, 60, 90]) {
    const state = evaluateTemporalChartState(timeline, 30, 91, frame);
    const visible = selectTopRankedValues(state.rankedValues, 2);
    const canonicalLeader = Math.max(...state.targetValues.map((item) => item.value));
    assert.equal(visible.length, 2);
    assert.equal(Math.max(...visible.map((item) => state.targetValues.find((target) => target.category === item.category)!.value)), canonicalLeader);
    assert.ok(axis.evaluate(state.currentTime).maximum >= canonicalLeader + axis.scale.padding - 1e-12);
  }
  assert.equal(selectTopRankedValues(evaluateTemporalChartState(timeline, 30, 91, 30).rankedValues, 2)[0]!.category, 'Market 2');
  assert.deepEqual(axis.evaluate(time(0)), createBarValueAxisEvaluator(chart, true, fullDomain).evaluate(time(0)));
});

test('toggle OFF fixes the full domain from the first frame through seeking', () => {
  const axis = createBarValueAxisEvaluator(chart, false, fullDomain);
  assert.equal(axis.dynamic, false);
  for (const day of [0, 1, 3, 2, 0]) assert.deepEqual(axis.evaluate(time(day)), fullDomain);
  assert.equal(isDynamicValueAxisEnabled(false, 'probability', chart.axes), false);
  assert.equal(isDynamicValueAxisEnabled(true, 'probability', chart.axes), true);
  assert.equal(isDynamicValueAxisEnabled(true, 'currency', {...chart.axes, y_min: null, y_max: null}), true);
  assert.equal(isDynamicValueAxisEnabled(true, 'probability', {...chart.axes, y_max: 2}), false);
});

test('ordinary horizontal bars retain fixed category rows while a race still follows canonical ranks', () => {
  for (const frame of [0, 15, 30, 60, 90]) {
    const state = evaluateTemporalChartState(timeline, 30, 91, frame);
    const fixed = getBarPresentationValues(chart.bar_data, state, false);
    assert.deepEqual(fixed.map((item) => item.rankPosition), [0, 1, 2, 3]);
    assert.deepEqual(fixed.map((item) => item.category), chart.bar_data.map((item) => item.category));
    for (const datum of fixed) assert.equal(datum.value, state.values.find((item) => item.category === datum.category)!.value);
    assert.equal(getBarPresentationValues(chart.bar_data, state, true), state.rankedValues);
  }
});

test('legacy inputs enable dynamic scaling, explicit OFF persists, invalid toggles fail', () => {
  const legacy = parseVideoInput(sample);
  assert.equal(legacy.design_profile.dynamic_axis_scaling, true);
  assert.equal(parseVideoInput({...sample, design_profile: {...legacy.design_profile, dynamic_axis_scaling: false}}).design_profile.dynamic_axis_scaling, false);
  assert.throws(() => parseVideoInput({...sample, design_profile: {...legacy.design_profile, dynamic_axis_scaling: 'off'}}));
});

test('bar scale is continuous at source boundaries and reuses the resolved preview plan', () => {
  const scale = {minimum: 0, padding: 0.04};
  const axis = createBarValueAxisEvaluator(chart, true, {minimum: 0, maximum: 0.99}, scale);
  assert.ok(Math.abs(axis.evaluate(time(1) + 1).maximum - axis.evaluate(time(1) - 1).maximum) < 1e-7);
  assert.equal(axis.scale, scale);
  assert.equal(axis.evaluate(time(3)).maximum, 0.99);
  assert.ok(Math.abs(axis.evaluate(time(0)).maximum - 0.44) < 1e-12);
});
