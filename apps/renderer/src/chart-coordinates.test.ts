import assert from 'node:assert/strict';
import test from 'node:test';
import {
  calculateFollowAndExpandState,
  getCurrentTime,
  getTimeDomain,
  getFollowAndExpandDomain,
  getInitialFollowWindow,
  getNiceTicks,
  getPointsThroughTime,
  getRevealingVisibleDomain,
  getValueDomain,
  mapProbabilityToY,
  mapTimestampToX,
  mapValueToY,
  pointsToSvgPath,
  type ChartBounds,
} from './chart-coordinates';

const bounds: ChartBounds = {x: 80, y: 40, width: 800, height: 600};
const points = [
  {timestamp: '2026-07-09T12:00:00Z', value: 0.2},
  {timestamp: '2026-07-09T12:10:00Z', value: 0.8},
];

test('maps timestamps to the horizontal chart bounds', () => {
  const domain = getTimeDomain(points);

  assert.equal(mapTimestampToX(points[0]!.timestamp, domain, bounds), 80);
  assert.equal(mapTimestampToX(points[1]!.timestamp, domain, bounds), 880);
  assert.equal(mapTimestampToX('2026-07-09T12:05:00Z', domain, bounds), 480);
});

test('derives domains from large Polymarket-sized histories without spread overflow', () => {
  const largeHistory = Array.from({length: 20_000}, (_, index) => ({
    timestamp: new Date(Date.UTC(2026, 0, 1, 0, index)).toISOString(),
    value: (index % 100) / 100,
  }));
  const domain = getTimeDomain(largeHistory);
  assert.equal(domain.start, Date.parse(largeHistory[0]!.timestamp));
  assert.equal(domain.end, Date.parse(largeHistory.at(-1)!.timestamp));
  assert.deepEqual(getValueDomain(largeHistory, 'number'), {minimum: 0, maximum: 0.99});
});

test('centers a single-timestamp domain horizontally', () => {
  const domain = getTimeDomain([points[0]!]);

  assert.equal(mapTimestampToX(points[0]!.timestamp, domain, bounds), 480);
});

test('follow-and-expand waits until the endpoint reaches the threshold', () => {
  const domain = {start: 0, end: 100};
  assert.equal(getFollowAndExpandDomain(domain, 0.1).end, 25);
  assert.equal(getFollowAndExpandDomain(domain, 0.195).end, 25);
  assert.ok(getFollowAndExpandDomain(domain, 0.4).end > 25);
  assert.ok(getFollowAndExpandDomain(domain, 1).end > 100);
});

const dailyPoints = Array.from({length: 120}, (_, index) => ({
  timestamp: new Date(Date.UTC(2026, 0, 1 + index)).toISOString(),
  value: index,
}));

test('starts daily multi-month data in a small cadence-aware window', () => {
  assert.equal(getInitialFollowWindow(dailyPoints), 10 * 24 * 60 * 60 * 1000);
});

test('follows only after the endpoint reaches the configured threshold', () => {
  const domain = getTimeDomain(dailyPoints);
  const initialWindowDuration = getInitialFollowWindow(dailyPoints);
  const before = calculateFollowAndExpandState({
    currentTime: domain.start + initialWindowDuration * 0.77,
    firstTimestamp: domain.start,
    lastTimestamp: domain.end,
    initialWindowDuration,
  });
  const atThreshold = calculateFollowAndExpandState({
    currentTime: before.followStartTime,
    firstTimestamp: domain.start,
    lastTimestamp: domain.end,
    initialWindowDuration,
  });
  const after = calculateFollowAndExpandState({
    currentTime: before.followStartTime + 24 * 60 * 60 * 1000,
    firstTimestamp: domain.start,
    lastTimestamp: domain.end,
    initialWindowDuration,
  });

  assert.equal(before.visibleDomainEnd, domain.start + initialWindowDuration);
  assert.equal(atThreshold.visibleDomainEnd, domain.start + initialWindowDuration);
  assert.equal(after.isFollowing, true);
  assert.ok(after.visibleDomainEnd > atThreshold.visibleDomainEnd);
  assert.ok(Math.abs(after.endpointScreenRatio - 0.78) < 0.000_001);
});

test('does not reveal ticks beyond the continuous current time', () => {
  const domain = getTimeDomain(dailyPoints);
  const currentTime = domain.start + 5 * 24 * 60 * 60 * 1000;
  const state = calculateFollowAndExpandState({
    currentTime,
    firstTimestamp: domain.start,
    lastTimestamp: domain.end,
    initialWindowDuration: getInitialFollowWindow(dailyPoints),
  });
  assert.ok(state.visibleDomainEnd > currentTime);
  assert.equal(Math.min(state.visibleDomainEnd, currentTime), currentTime);
});

test('grows the domain monotonically and reaches the final point only at the last frame', () => {
  const domain = getTimeDomain(dailyPoints);
  const initialWindowDuration = getInitialFollowWindow(dailyPoints);
  const states = [0, 0.1, 0.5, 0.9, 1].map((progress) => calculateFollowAndExpandState({
    currentTime: getCurrentTime(domain, progress),
    firstTimestamp: domain.start,
    lastTimestamp: domain.end,
    initialWindowDuration,
  }));
  assert.deepEqual(states.map((state) => state.visibleDomainEnd), [...states.map((state) => state.visibleDomainEnd)].sort((a, b) => a - b));
  assert.equal(states.at(-1)!.currentTime, domain.end);
  assert.ok(states.at(-1)!.visibleDomainEnd > domain.end);
});

test('keeps the endpoint at the threshold through the final frame', () => {
  const domain = getTimeDomain(dailyPoints);
  const window = getInitialFollowWindow(dailyPoints);
  for (const progress of [0.5, 0.75, 0.9, 0.99, 1]) {
    const state = calculateFollowAndExpandState({
      currentTime: getCurrentTime(domain, progress),
      firstTimestamp: domain.start,
      lastTimestamp: domain.end,
      initialWindowDuration: window,
      followThreshold: 0.78,
    });
    assert.ok(state.isFollowing);
    assert.ok(Math.abs(state.endpointScreenRatio - 0.78) < 0.000_001);
  }
});

test('uses a fixed 75 percent endpoint position for the revealing domain', () => {
  const domain = {start: 0, end: 120};
  const half = getRevealingVisibleDomain(domain, 60);
  const final = getRevealingVisibleDomain(domain, 120);
  assert.deepEqual(half.visibleDomain, {start: 0, end: 80});
  assert.equal(half.endpointScreenRatio, 0.75);
  assert.equal(final.visibleDomain.end, 160);
  assert.equal(final.finalDomainEnd, 160);
  assert.equal(final.endpointScreenRatio, 0.75);
});

test('uses a stable nonzero revealing domain at the first frame and final hold', () => {
  const domain = getTimeDomain(dailyPoints);
  const initialSpan = getInitialFollowWindow(dailyPoints);
  const first = getRevealingVisibleDomain(domain, domain.start, 0.75, initialSpan);
  const next = getRevealingVisibleDomain(domain, domain.start + 1, 0.75, initialSpan);
  const final = getRevealingVisibleDomain(domain, domain.end, 0.75, initialSpan);
  const heldFinal = getRevealingVisibleDomain(domain, domain.end + initialSpan, 0.75, initialSpan);

  assert.equal(first.visibleDomain.end - first.visibleDomain.start, initialSpan);
  assert.deepEqual(next.visibleDomain, first.visibleDomain);
  assert.deepEqual(heldFinal.visibleDomain, final.visibleDomain);
  assert.equal(final.endpointScreenRatio, 0.75);
});

test('interpolates a sparse endpoint continuously between source observations', () => {
  const visible = getPointsThroughTime(points, Date.parse('2026-07-09T12:05:00Z'));
  assert.deepEqual(visible.at(-1), {timestamp: '2026-07-09T12:05:00.000Z', value: 0.5});
});

test('does not duplicate the first point at the exact animation boundary', () => {
  const points = [
    {timestamp: '2026-01-01T00:00:00.000Z', value: 0.2},
    {timestamp: '2026-01-02T00:00:00.000Z', value: 0.4},
  ];

  assert.deepEqual(getPointsThroughTime(points, Date.parse(points[0]!.timestamp)), [points[0]]);
});

test('keeps a late-starting series absent until its first real observation', () => {
  const lateSeries = [
    {timestamp: '2026-07-09T12:10:00Z', value: 0.4},
    {timestamp: '2026-07-09T12:20:00Z', value: 0.7},
  ];
  assert.deepEqual(getPointsThroughTime(lateSeries, Date.parse('2026-07-09T12:05:00Z')), []);
  assert.deepEqual(getPointsThroughTime(lateSeries, Date.parse('2026-07-09T12:15:00Z')).at(-1), {
    timestamp: '2026-07-09T12:15:00.000Z', value: 0.55,
  });
});

test('maps probability values from zero at the bottom to one at the top', () => {
  const domain = getValueDomain(points, 'probability');

  assert.deepEqual(domain, {minimum: 0, maximum: 1});
  assert.equal(mapProbabilityToY(0, bounds), 640);
  assert.equal(mapProbabilityToY(0.5, bounds), 340);
  assert.equal(mapProbabilityToY(1, bounds), 40);
  assert.equal(mapValueToY(0.5, domain, bounds), 340);
});

test('maps generic numeric values using their observed value domain', () => {
  const domain = getValueDomain(
    [
      {timestamp: '2026-07-09T12:00:00Z', value: 1000},
      {timestamp: '2026-07-09T12:10:00Z', value: 2000},
    ],
    'currency',
  );

  assert.deepEqual(domain, {minimum: 1000, maximum: 2000});
  assert.equal(mapValueToY(1000, domain, bounds), 640);
  assert.equal(mapValueToY(2000, domain, bounds), 40);
});

test('maps count values without applying a probability range', () => {
  const domain = getValueDomain(
    [
      {timestamp: '2026-07-09T12:00:00Z', value: 1200},
      {timestamp: '2026-07-09T12:10:00Z', value: 4500},
    ],
    'count',
  );

  assert.deepEqual(domain, {minimum: 1200, maximum: 4500});
  assert.equal(mapValueToY(1200, domain, bounds), 640);
  assert.equal(mapValueToY(4500, domain, bounds), 40);
});

test('maps negative values over their observed domain', () => {
  const domain = getValueDomain(
    [
      {timestamp: '2026-07-09T12:00:00Z', value: -25},
      {timestamp: '2026-07-09T12:10:00Z', value: 75},
    ],
    'number',
  );

  assert.deepEqual(domain, {minimum: -25, maximum: 75});
  assert.equal(mapValueToY(-25, domain, bounds), 640);
  assert.equal(mapValueToY(0, domain, bounds), 490);
  assert.equal(mapValueToY(75, domain, bounds), 40);
});

test('pads constant-value series so mapping remains finite', () => {
  const domain = getValueDomain(
    [
      {timestamp: '2026-07-09T12:00:00Z', value: 5000},
      {timestamp: '2026-07-09T12:10:00Z', value: 5000},
    ],
    'currency',
  );

  assert.deepEqual(domain, {minimum: 4500, maximum: 5500});
  assert.equal(mapValueToY(5000, domain, bounds), 340);
  assert.equal(mapValueToY(5, {minimum: 5, maximum: 5}, bounds), 340);
});

test('creates a compact SVG path from mapped coordinates', () => {
  assert.equal(pointsToSvgPath([{x: 80, y: 520}, {x: 880, y: 160}]), 'M 80 520 L 880 160');
});

test('builds rounded deterministic axis ticks', () => {
  assert.deepEqual(getNiceTicks(11, 94), {
    minimum: 0,
    maximum: 100,
    values: [0, 25, 50, 75, 100],
  });
  assert.deepEqual(getNiceTicks(0.12, 0.83), {
    minimum: 0,
    maximum: 1,
    values: [0, 0.25, 0.5, 0.75, 1],
  });
});
