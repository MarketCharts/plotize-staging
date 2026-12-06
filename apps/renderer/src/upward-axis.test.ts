import assert from 'node:assert/strict';
import test from 'node:test';
import {createUpwardAxisEvaluator, getTicksWithinDomain, resolveUpwardAxisScale} from './chart-coordinates';
import {getCanonicalTemporalPosition} from './temporal-progress';

const points = (values: number[], days = values.map((_, index) => index)) => values.map((value, index) => ({timestamp: new Date(Date.UTC(2026, 0, 1 + days[index]!)).toISOString(), value}));
const time = (day: number) => Date.UTC(2026, 0, 1) + day * 86400000;

test('expands exactly with record highs and keeps padding in data units through falls', () => {
  const axis = createUpwardAxisEvaluator([points([55000, 58000, 70000, 30000, 90000])], {minimum: 0, padding: 5000});
  assert.deepEqual([0, 1, 2, 3, 4].map((day) => axis.evaluate(time(day)).maximum), [60000, 63000, 75000, 75000, 95000]);
  assert.equal(axis.evaluate(time(1.5)).maximum, 69000);
  assert.equal(axis.scale.padding, 5000);
});

test('future highs never affect initialization; ticks never round the maximum', () => {
  const axis = createUpwardAxisEvaluator([points([55, 1000])]);
  assert.equal(axis.scale.padding, 5.5);
  assert.equal(axis.evaluate(time(0)).maximum, 60.5);
  assert.ok(getTicksWithinDomain(axis.evaluate(time(0))).every((tick) => tick <= 60.5));
});

test('all categories contribute before race Top-N selection, including late series', () => {
  const axis = createUpwardAxisEvaluator([points([10, 12, 9]), points([5, 60, 4]), points([100], [2])]);
  assert.equal(axis.evaluate(time(0)).maximum, 11);
  assert.equal(axis.evaluate(time(1)).maximum, 61);
  assert.equal(axis.evaluate(time(2)).maximum, 101);
});

test('negative and mixed-sign data keep a safe fixed lower bound and zero baseline', () => {
  for (const values of [[-10, -50, -5], [-10, 0, 30], [0, 0, 0]]) {
    const axis = createUpwardAxisEvaluator([points(values)]);
    for (let day = 0; day < values.length; day++) {
      const domain = axis.evaluate(time(day));
      assert.ok(domain.minimum <= Math.min(...values, 0));
      assert.ok(domain.maximum > 0);
      assert.ok(domain.maximum > values[day]!);
      assert.equal(domain.minimum, axis.scale.minimum);
    }
  }
  const negative = createUpwardAxisEvaluator([points([-10, -50, -5])]);
  assert.equal(negative.evaluate(time(2)).maximum - negative.evaluate(time(0)).maximum, 5);
  assert.equal(negative.evaluate(time(1)).maximum, negative.evaluate(time(0)).maximum);
});

test('irregular timestamps expand continuously and seeking or restarting is independent of render order', () => {
  const source = points([10, 50, 20, 70], [0, 3, 4, 9]);
  const axis = createUpwardAxisEvaluator([source]);
  const before = axis.evaluate(time(2.999)).maximum;
  const after = axis.evaluate(time(3.001)).maximum;
  assert.ok(after - before < 0.02);
  assert.equal(axis.evaluate(time(9)).maximum, 71);
  assert.equal(axis.evaluate(time(0)).maximum, 11);
  assert.deepEqual(axis.evaluate(time(2)), createUpwardAxisEvaluator([source]).evaluate(time(2)));
  for (const seconds of [15, 30, 60]) {
    const frames = seconds * 30;
    const position = getCanonicalTemporalPosition({start: time(0), end: time(9)}, (frames - 1) / 3, frames);
    assert.equal(position.timestamp, time(3));
    assert.equal(axis.evaluate(position.timestamp).maximum, 51);
  }
});

test('a resolved Python-style padding plan is reused exactly', () => {
  const source = points([24, 40, 28]);
  assert.deepEqual(resolveUpwardAxisScale([24], [24, 40, 28]), {minimum: 0, padding: 2.4000000000000004});
  const plan = {minimum: 0, padding: 2.4};
  const axis = createUpwardAxisEvaluator([source], plan);
  assert.equal(axis.scale, plan);
  assert.deepEqual(axis.evaluate(time(2)), {minimum: 0, maximum: 42.4});
});
