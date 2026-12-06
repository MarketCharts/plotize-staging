import assert from 'node:assert/strict';
import test from 'node:test';
import {
  getBarRaceValuesAtPosition,
  getBarRaceValuesAtTime,
  getCategoryFocus,
  getGlobalTimelinePosition,
  getHorizontalBarValueLabelPlacement,
  getScheduledHighlightState,
  getScheduledStoryState,
  getTimelinePositionForTimestamp,
} from './category-highlights';

const timeline = [
  {timestamp: '2026-01-01T00:00:00Z', values: [{category: 'Alpha', value: 40}, {category: 'Beta', value: 60}]},
  {timestamp: '2026-01-02T00:00:00Z', values: [{category: 'Alpha', value: 60}, {category: 'Beta', value: 40}]},
];

const increase = {
  change: 20,
  end_timestamp: '2026-01-02T00:00:00Z',
  end_value: 60,
  series_id: 'alpha',
  start_timestamp: '2026-01-01T00:00:00Z',
  start_value: 40,
};

test('keeps timeline animation continuous while the highlight is active', () => {
  assert.equal(getGlobalTimelinePosition(49, 100, 3) < getGlobalTimelinePosition(50, 100, 3), true);
  assert.equal(getTimelinePositionForTimestamp(timeline, '2026-01-01T12:00:00Z'), 0.5);
});

test('schedules a research annotation without inventing movement geometry', () => {
  const entries = [{
    highlight_id: 'research-1',
    start_seconds: 3,
    end_seconds: 7,
    fade_in_seconds: 0.5,
    fade_out_seconds: 0.5,
    priority: 0,
  }];
  const annotations = [{
    id: 'research-1',
    source_type: 'research' as const,
    start_timestamp: '2026-01-01T12:00:00Z',
    end_timestamp: '2026-01-01T12:00:00Z',
    headline: 'A cited external event',
    related_series_ids: [],
  }];

  assert.equal(getScheduledStoryState(60, 30, entries, annotations), null);
  assert.equal(getScheduledStoryState(120, 30, entries, annotations)?.annotation.id, 'research-1');
  assert.equal(getScheduledStoryState(120, 30, entries, annotations)?.opacity, 1);
});

test('manual annotations share scheduling and fade behavior without a movement', () => {
  const annotations = [{
    id: 'custom-1', source_type: 'manual' as const,
    start_timestamp: '2026-01-01T12:00:00Z',
    end_timestamp: '2026-01-01T15:00:00Z',
    headline: 'Custom title', related_series_ids: ['alpha'],
  }];
  const entries = [{highlight_id: 'custom-1', start_seconds: 3, end_seconds: 7,
    fade_in_seconds: 0.5, fade_out_seconds: 0.5, priority: 0}];
  assert.equal(getScheduledStoryState(60, 30, entries, annotations), null);
  assert.equal(getScheduledStoryState(120, 30, entries, annotations)?.opacity, 1);
  assert.equal(getScheduledStoryState(210, 30, entries, annotations), null);
  assert.equal(getScheduledHighlightState(120, 30, entries, []), null);
});

test('moves horizontal bar ranks continuously while preserving interpolated values', () => {
  const bars = getBarRaceValuesAtPosition(timeline, 0.5);
  assert.deepEqual(bars.map((bar) => bar.value), [50, 50]);
  assert.deepEqual(bars.map((bar) => bar.rankPosition), [0.5, 0.5]);
});

test('uses the same timestamp-evaluated values for horizontal bar geometry and labels', () => {
  const irregularTimeline = [
    {timestamp: '2026-01-01T00:00:00Z', values: [{category: 'Alpha', value: 10}, {category: 'Beta', value: 20}]},
    {timestamp: '2026-01-02T00:00:00Z', values: [{category: 'Alpha', value: 20}, {category: 'Beta', value: 22}]},
    {timestamp: '2026-01-11T00:00:00Z', values: [{category: 'Alpha', value: 40}, {category: 'Beta', value: 40}]},
  ];
  const bars = getBarRaceValuesAtTime(irregularTimeline, Date.parse('2026-01-06T00:00:00Z'));

  assert.ok(Math.abs(bars[0]!.value - (20 + 20 * (4 / 9))) < 0.000001);
  assert.ok(Math.abs(bars[1]!.value - (22 + 18 * (4 / 9))) < 0.000001);
});

test('uses the persisted highlight schedule without overlapping active movements', () => {
  const movement = {
    id: 'movement-1',
    ...increase,
    absolute_change: 20,
    relative_change: 0.5,
    score: 1,
    score_components: {},
    direction: 'increase' as const,
    movement_type: 'custom' as const,
    duration: 'P1D',
  };
  const entries = [{
    highlight_id: movement.id,
    start_seconds: 2,
    end_seconds: 8,
    fade_in_seconds: 1,
    fade_out_seconds: 1,
    priority: 0,
  }];

  assert.equal(getScheduledHighlightState(30, 30, entries, [movement]), null);
  assert.equal(getScheduledHighlightState(75, 30, entries, [movement])?.opacity, 0.5);
  assert.equal(getScheduledHighlightState(120, 30, entries, [movement])?.opacity, 1);
  assert.equal(getScheduledHighlightState(225, 30, entries, [movement])?.opacity, 0.5);
  assert.equal(getScheduledHighlightState(240, 30, entries, [movement]), null);
});

test('fades a complete three-second highlight smoothly in, holds, and fades out', () => {
  const movement = {
    id: 'movement-fade',
    ...increase,
    absolute_change: 20,
    relative_change: 0.5,
    score: 1,
    score_components: {},
    direction: 'increase' as const,
    movement_type: 'custom' as const,
    duration: 'P1D',
  };
  const entries = [{highlight_id: movement.id, start_seconds: 2, end_seconds: 5, fade_in_seconds: 0.3, fade_out_seconds: 0.3, priority: 0}];
  const atStart = getScheduledHighlightState(60, 30, entries, [movement]);
  const fadingIn = getScheduledHighlightState(64, 30, entries, [movement]);
  const held = getScheduledHighlightState(75, 30, entries, [movement]);
  const fadingOut = getScheduledHighlightState(146, 30, entries, [movement]);

  assert.equal(atStart?.opacity, 0);
  assert.ok((fadingIn?.opacity ?? 0) > 0 && (fadingIn?.opacity ?? 0) < 1);
  assert.equal(held?.opacity, 1);
  assert.ok((fadingOut?.opacity ?? 0) > 0 && (fadingOut?.opacity ?? 0) < 1);
});

test('keeps highlights bound to their stable series IDs after ranking and label changes', () => {
  const categorySeriesIds = {Alpha: 'alpha', Beta: 'beta'};
  const rankedAndRenamed = [{category: 'Beta', value: 60}, {category: 'Alpha', value: 40}];

  assert.deepEqual(
    getCategoryFocus(categorySeriesIds, rankedAndRenamed, {...increase, series_id: 'alpha'}),
    {category: 'Alpha', index: 1},
  );
  assert.deepEqual(
    getCategoryFocus(categorySeriesIds, rankedAndRenamed, {...increase, series_id: 'beta'}),
    {category: 'Beta', index: 0},
  );
});

test('starts category emphasis at the scheduled canonical timestamp', () => {
  const movement = {
    id: 'movement-1',
    ...increase,
    absolute_change: 20,
    relative_change: 0.5,
    score: 1,
    score_components: {},
    direction: 'increase' as const,
    movement_type: 'custom' as const,
    duration: 'P1D',
  };
  const entries = [{
    highlight_id: movement.id,
    start_seconds: 2,
    end_seconds: 8,
    fade_in_seconds: 1,
    fade_out_seconds: 1,
    priority: 0,
  }];
  const before = getScheduledHighlightState(59, 30, entries, [movement]);
  const atStart = getScheduledHighlightState(60, 30, entries, [movement]);
  const scheduled = getScheduledHighlightState(68, 30, entries, [movement]);

  assert.equal(before, null);
  assert.ok(atStart != null);
  assert.equal(atStart.opacity, 0);
  assert.ok(scheduled != null);
  assert.ok(Math.abs(scheduled.opacity - 0.1754074074074074) < 1e-9);
});

test('keeps horizontal value labels in their reserved right-side lane', () => {
  assert.deepEqual(getHorizontalBarValueLabelPlacement(840), {textAnchor: 'start', x: 852});
});

test('keeps a horizontal value label attached to its own moving bar end', () => {
  assert.equal(getHorizontalBarValueLabelPlacement(320).x, 332);
  assert.equal(getHorizontalBarValueLabelPlacement(640).x, 652);
});
