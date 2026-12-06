import assert from 'node:assert/strict';
import test from 'node:test';
import {mapTimestampToX} from './chart-coordinates';
import {
  addUtcMonthsSafely,
  chooseNaturalInterval,
  createCanonicalTickRegistry,
  createRevealingTickPlans,
  createTimeTickPlan,
  filterCanonicalTicks,
  filterRevealedTicks,
  formatCurrentTemporalTime,
  generateCalendarTicks,
  generateTemporalTicks,
  getNaturalIntervalDuration,
  getRevealingTickPlan,
  getTimelineTimestamp,
} from './time-ticks';

const january = Date.parse('2026-01-12T00:00:00Z');
const april = Date.parse('2026-04-30T00:00:00Z');

const monthTicks = (currentTime: string) => generateTemporalTicks({
  visibleDomainStart: january,
  visibleDomainEnd: april,
  currentTime: Date.parse(currentTime),
  granularity: 'month',
});

test('shows January exactly once for a January-only current time', () => {
  const ticks = monthTicks('2026-01-31T23:59:59Z');
  assert.deepEqual(ticks.map((tick) => [tick.key, tick.label]), [['month:2026-01', 'Jan 2026']]);
});

test('reveals each month only when the active line reaches its boundary', () => {
  assert.equal(monthTicks('2026-01-31T23:59:59Z').some((tick) => tick.key === 'month:2026-02'), false);
  const february = monthTicks('2026-02-01T00:00:00Z');
  assert.equal(february.filter((tick) => tick.key === 'month:2026-02').length, 1);
  assert.deepEqual(february.map((tick) => tick.label), ['Jan 2026', 'Feb 2026']);
});

test('uses calendar boundaries across different month lengths and years', () => {
  const ticks = generateTemporalTicks({
    visibleDomainStart: Date.parse('2025-12-12T00:00:00Z'),
    visibleDomainEnd: Date.parse('2026-03-31T00:00:00Z'),
    currentTime: Date.parse('2026-03-01T00:00:00Z'),
    granularity: 'month',
  });
  assert.deepEqual(ticks.map((tick) => tick.key), ['month:2025-12', 'month:2026-01', 'month:2026-02', 'month:2026-03']);
});

test('does not reveal future ticks when the visible domain has follow padding', () => {
  const ticks = generateTemporalTicks({
    visibleDomainStart: january,
    visibleDomainEnd: april,
    currentTime: Date.parse('2026-02-15T00:00:00Z'),
    granularity: 'month',
  });
  assert.ok(ticks.every((tick) => tick.timestamp <= Date.parse('2026-02-15T00:00:00Z')));
  assert.deepEqual(ticks.map((tick) => tick.key), ['month:2026-01', 'month:2026-02']);
});

test('uses unique semantic keys for leap-year daily periods', () => {
  const ticks = generateTemporalTicks({
    visibleDomainStart: Date.parse('2024-02-28T12:00:00Z'),
    visibleDomainEnd: Date.parse('2024-03-02T00:00:00Z'),
    currentTime: Date.parse('2024-03-02T00:00:00Z'),
    granularity: 'day',
  });
  assert.deepEqual(ticks.map((tick) => tick.key), ['day:2024-02-28', 'day:2024-02-29', 'day:2024-03-01', 'day:2024-03-02']);
  assert.equal(new Set(ticks.map((tick) => tick.key)).size, ticks.length);
});

test('keeps February immutable when March becomes eligible', () => {
  const registry = createCanonicalTickRegistry({start: january, end: april}, 'month');
  const februaryTimestamp = registry.find((tick) => tick.key === 'month:2026-02')!.timestamp;
  const inFebruary = filterCanonicalTicks(registry, {start: january, end: april}, Date.parse('2026-02-15T00:00:00Z'));
  const inMarch = filterCanonicalTicks(registry, {start: january, end: april}, Date.parse('2026-03-15T00:00:00Z'));

  assert.equal(inFebruary.find((tick) => tick.key === 'month:2026-02')!.timestamp, februaryTimestamp);
  assert.equal(inMarch.find((tick) => tick.key === 'month:2026-02')!.timestamp, februaryTimestamp);
  assert.equal(inMarch.some((tick) => tick.key === 'month:2026-03'), true);
});

test('positions an existing tick only from its timestamp and continuous domain', () => {
  const registry = createCanonicalTickRegistry({start: january, end: april}, 'month');
  const february = registry.find((tick) => tick.key === 'month:2026-02')!;
  const bounds = {x: 170, y: 40, width: 690, height: 470};
  const before = {start: january, end: Date.parse('2026-03-10T00:00:00Z')};
  const after = {start: january, end: Date.parse('2026-03-10T00:00:00Z') + 60_000};

  const beforeX = mapTimestampToX(new Date(february.timestamp).toISOString(), before, bounds);
  const afterX = mapTimestampToX(new Date(february.timestamp).toISOString(), after, bounds);
  assert.ok(afterX < beforeX);
  assert.ok(Math.abs(afterX - beforeX) < 0.01);
});

test('formats the current date one granularity finer than the axis', () => {
  const timestamp = Date.parse('2026-02-03T14:05:00Z');
  assert.equal(formatCurrentTemporalTime(timestamp, 'year'), 'Feb 2026');
  assert.equal(formatCurrentTemporalTime(timestamp, 'month'), '3 Feb');
  assert.equal(formatCurrentTemporalTime(timestamp, 'day'), '3 Feb, 14:05');
});

test('returns a continuous timestamp between adjacent source observations', () => {
  assert.equal(
    getTimelineTimestamp(['2026-01-01T00:00:00Z', '2026-01-03T00:00:00Z'], 0.5),
    '2026-01-02T00:00:00.000Z',
  );
});

test('chooses natural intervals across every calendar scale', () => {
  const start = Date.parse('2026-01-01T00:00:00Z');
  const choose = (duration: number) => chooseNaturalInterval({start, end: start + duration}, 5);
  assert.deepEqual(choose(4 * 60 * 60 * 1000), {unit: 'hour', interval: 1});
  assert.deepEqual(choose(12 * 24 * 60 * 60 * 1000), {unit: 'day', interval: 3});
  assert.deepEqual(choose(40 * 24 * 60 * 60 * 1000), {unit: 'week', interval: 2});
  assert.deepEqual(choose(300 * 24 * 60 * 60 * 1000), {unit: 'month', interval: 2});
  assert.deepEqual(choose(8 * 365 * 24 * 60 * 60 * 1000), {unit: 'year', interval: 2});
});

test('builds denser initial and compact optimal revealing plans once', () => {
  const domain = {start: Date.parse('2025-01-01T00:00:00Z'), end: Date.parse('2026-01-01T00:00:00Z')};
  const plans = createRevealingTickPlans(domain);
  assert.equal(plans.switchProgress, 0.3);
  assert.equal(plans.initialPlan.targetLabelCount, 9);
  assert.equal(plans.optimalPlan.targetLabelCount, 6);
  assert.equal(plans.initialPlan.planningSpan, (domain.end - domain.start) * 0.3);
  assert.equal(plans.optimalPlan.planningSpan, domain.end - domain.start);
  assert.ok(getNaturalIntervalDuration(plans.initialPlan) < getNaturalIntervalDuration(plans.optimalPlan));
  assert.ok(plans.initialPlan.ticks.length > plans.optimalPlan.ticks.length);
  assert.notDeepEqual(plans.initialPlan.ticks, plans.optimalPlan.ticks);
  assert.equal(getRevealingTickPlan(plans, 0), plans.initialPlan);
  assert.equal(getRevealingTickPlan(plans, 0.1), plans.initialPlan);
  assert.equal(getRevealingTickPlan(plans, 0.299), plans.initialPlan);
  assert.equal(getRevealingTickPlan(plans, 0.3), plans.optimalPlan);
  assert.equal(getRevealingTickPlan(plans, 0.95), plans.optimalPlan);
});

test('regression: a multi-week revealing chart uses two-day ticks before the weekly switch', () => {
  const domain = {start: Date.parse('2026-08-01T00:00:00Z'), end: Date.parse('2026-09-12T00:00:00Z')};
  const plans = createRevealingTickPlans(domain);

  // Old calculation: 42d / 10 = 4.2d, which rounds to one week. The initial
  // phase now plans from 30% of the data: 12.6d / 9 = 1.4d, or two days.
  const oldFullDomainPlan = createTimeTickPlan(domain, 10);
  assert.deepEqual({unit: oldFullDomainPlan.unit, interval: oldFullDomainPlan.interval}, {unit: 'week', interval: 1});
  assert.deepEqual({unit: plans.initialPlan.unit, interval: plans.initialPlan.interval}, {unit: 'day', interval: 2});
  assert.deepEqual({unit: plans.optimalPlan.unit, interval: plans.optimalPlan.interval}, {unit: 'week', interval: 1});
  assert.ok(getNaturalIntervalDuration(plans.initialPlan) < getNaturalIntervalDuration(plans.optimalPlan));
  assert.notDeepEqual(plans.initialPlan.ticks, plans.optimalPlan.ticks);

  assert.equal(getRevealingTickPlan(plans, 0.299), plans.initialPlan);
  assert.equal(getRevealingTickPlan(plans, 0.3), plans.optimalPlan);
  assert.equal(getRevealingTickPlan(plans, 0.8), plans.optimalPlan);
  assert.deepEqual(plans.initialPlan.ticks.slice(0, 4).map((tick) => tick.label), ['Aug 1', 'Aug 3', 'Aug 5', 'Aug 7']);
  assert.deepEqual(plans.optimalPlan.ticks.slice(0, 4).map((tick) => tick.label), ['Aug 1', 'Aug 8', 'Aug 15', 'Aug 22']);
});

test('normalizes equivalent natural interval boundaries consistently', () => {
  assert.equal(getNaturalIntervalDuration({unit: 'hour', interval: 24}), 24 * 60 * 60 * 1000);
  assert.equal(getNaturalIntervalDuration({unit: 'day', interval: 7}), 7 * 24 * 60 * 60 * 1000);
  assert.equal(
    getNaturalIntervalDuration({unit: 'month', interval: 12}),
    getNaturalIntervalDuration({unit: 'year', interval: 1}),
  );
});

test('uses calendar-safe month additions from the thirty-first', () => {
  const januaryThirtyFirst = new Date('2026-01-31T15:20:00Z');
  assert.equal(addUtcMonthsSafely(januaryThirtyFirst, 1).toISOString(), '2026-02-28T15:20:00.000Z');
  assert.equal(addUtcMonthsSafely(januaryThirtyFirst, 2).toISOString(), '2026-03-31T15:20:00.000Z');
  const ticks = generateCalendarTicks(
    {start: januaryThirtyFirst.getTime(), end: Date.parse('2026-05-31T15:20:00Z')},
    {unit: 'month', interval: 1},
    'month-year',
  );
  assert.deepEqual(ticks.map((tick) => new Date(tick.timestamp).toISOString()), [
    '2026-01-31T15:20:00.000Z',
    '2026-02-28T15:20:00.000Z',
    '2026-03-31T15:20:00.000Z',
    '2026-04-30T15:20:00.000Z',
    '2026-05-31T15:20:00.000Z',
  ]);
});

test('uses January first boundaries for yearly plans while retaining the useful start tick', () => {
  const ticks = generateCalendarTicks(
    {start: Date.parse('2024-06-15T12:00:00Z'), end: Date.parse('2027-08-01T00:00:00Z')},
    {unit: 'year', interval: 1},
    'year',
  );
  assert.deepEqual(ticks.map((tick) => new Date(tick.timestamp).toISOString()), [
    '2024-06-15T12:00:00.000Z',
    '2025-01-01T00:00:00.000Z',
    '2026-01-01T00:00:00.000Z',
    '2027-01-01T00:00:00.000Z',
  ]);
});

test('keeps the start tick, removes future ticks, and prevents dense labels in narrow layouts', () => {
  const domain = {start: Date.parse('2026-01-01T00:00:00Z'), end: Date.parse('2027-01-01T00:00:00Z')};
  const plan = createTimeTickPlan(domain, 10);
  const current = Date.parse('2026-04-15T00:00:00Z');
  for (const plotWidth of [300, 480, 720, 960]) {
    const ticks = filterRevealedTicks(plan, {start: domain.start, end: Date.parse('2026-06-01T00:00:00Z')}, current, plotWidth, 22);
    assert.equal(ticks[0]?.timestamp, domain.start);
    assert.ok(ticks.every((tick) => tick.timestamp <= current));
    assert.ok(ticks.length <= plan.maximumVisibleLabels);
  }
});

test('keeps static plans single-stage and long-range labels free of times', () => {
  const domain = {start: Date.parse('2010-01-01T00:00:00Z'), end: Date.parse('2026-01-01T00:00:00Z')};
  const plan = createTimeTickPlan(domain, 6);
  assert.ok(plan.unit === 'year' || plan.unit === 'month');
  assert.ok(plan.ticks.every((tick) => !tick.label.includes(':')));
  assert.equal(plan.maximumVisibleLabels, 6);
});

test('keeps an intermediate compressed tick at 36px before the final timestamp', () => {
  const timestamps = ['2026-11-23T14:30:00Z', '2026-11-24T19:35:00Z', '2026-11-27T17:55:00Z'].map(Date.parse);
  const plan = createTimeTickPlan({start: timestamps[0]!, end: timestamps[2]!}, 3);
  plan.ticks = timestamps.map((timestamp, index) => ({
    timestamp,
    key: String(timestamp),
    label: ['23 Nov', '24 Nov', '27 Nov'][index]!,
  }));
  const map = (timestamp: number) => timestamps.indexOf(timestamp) * 284;
  const sizes = Object.fromEntries([...new Set('2347 Nov')].map(char => [char, 0.65]));
  const domain = {start: 0, end: 710};
  const visible = filterRevealedTicks(plan, domain, timestamps[2]! - 1, 565, 36, map, sizes);
  assert.deepEqual(visible.map(tick => tick.label), ['23 Nov', '24 Nov']);
  const final = filterRevealedTicks(plan, domain, timestamps[2]!, 565, 36, map, sizes);
  assert.deepEqual(final.map(tick => tick.label), ['23 Nov', '24 Nov', '27 Nov']);
});

test('uses readable UTC clock labels for short histories', () => {
  const domain = {start: Date.parse('2026-08-01T14:30:00Z'), end: Date.parse('2026-08-01T20:30:00Z')};
  const plan = createTimeTickPlan(domain, 5);
  assert.equal(plan.unit, 'hour');
  assert.equal(plan.formatter, 'hour');
  assert.equal(plan.ticks[0]?.label, '2:30 PM');
});

test('formats visible tick labels with readable UTC month names and clock times', () => {
  const hourlyAcrossDays = createTimeTickPlan(
    {start: Date.parse('2026-08-01T14:00:00Z'), end: Date.parse('2026-08-02T16:00:00Z')},
    6,
  );
  assert.equal(hourlyAcrossDays.formatter, 'hour-date');
  assert.equal(hourlyAcrossDays.ticks[0]?.label, 'Aug 1, 2 PM');

  const crossYear = createTimeTickPlan(
    {start: Date.parse('2025-12-20T00:00:00Z'), end: Date.parse('2026-01-10T00:00:00Z')},
    6,
  );
  assert.ok(crossYear.ticks.every((tick) => /^[A-Z][a-z]{2} \d{1,2}, \d{4}$/.test(tick.label)));
});

test('regression: a year-long revealing chart never emits the old clustered monthly label count', () => {
  const domain = {start: Date.parse('2025-01-01T00:00:00Z'), end: Date.parse('2026-01-01T00:00:00Z')};
  const plans = createRevealingTickPlans(domain);
  const current = Date.parse('2025-12-15T00:00:00Z');
  const initial = filterRevealedTicks(plans.initialPlan, {start: domain.start, end: Date.parse('2026-01-01T00:00:00Z')}, current, 650, 24);
  const optimal = filterRevealedTicks(plans.optimalPlan, {start: domain.start, end: Date.parse('2026-01-01T00:00:00Z')}, current, 650, 24);
  assert.ok(initial.length <= 10);
  assert.ok(optimal.length <= 5);
  assert.ok(initial.length < 20);
});
