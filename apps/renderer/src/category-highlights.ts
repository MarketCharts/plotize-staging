import {interpolate} from 'remotion';
import {
  evaluateTimelineAtTime,
  type InterpolationPolicy,
  type TimelineFrame,
  type TimelineValue,
} from './animation';
import type {HighlightTimelineEntry, Movement, StoryAnnotation} from './video-input';

export type CategoryMovement = {
  change: number;
  end_timestamp: string;
  end_value: number;
  series_id: string | null;
  start_timestamp: string;
  start_value: number;
};

export type BarRaceDatum<T extends TimelineValue = TimelineValue> = T & {
  rankPosition: number;
};

const clamp = (value: number, minimum: number, maximum: number): number => {
  return Math.min(Math.max(value, minimum), maximum);
};

export type ScheduledHighlightState = {
  movement: Movement;
  opacity: number;
};

export type ScheduledStoryState = {
  annotation: StoryAnnotation;
  opacity: number;
};

export type CategoryFocus = {
  category: string;
  index: number;
};

/** Resolve the verified series target without deriving new analytical facts. */
export const getCategoryFocus = (
  categorySeriesIds: Readonly<Record<string, string>>,
  values: readonly TimelineValue[],
  movement: Pick<CategoryMovement, 'series_id'> | null,
): CategoryFocus | null => {
  if (movement?.series_id == null) return null;
  const index = values.findIndex((value) => categorySeriesIds[value.category] === movement.series_id);
  const category = values[index]?.category;
  return index < 0 || category == null ? null : {category, index};
};

export const getScheduledHighlightState = (
  frame: number,
  fps: number,
  entries: readonly HighlightTimelineEntry[],
  movements: readonly Movement[],
): ScheduledHighlightState | null => {
  const seconds = frame / fps;
  const entry = entries.find(
    (candidate) => seconds >= candidate.start_seconds && seconds < candidate.end_seconds,
  );
  if (entry == null) {
    return null;
  }
  const movement = movements.find((candidate) => candidate.id === entry.highlight_id);
  if (movement == null) {
    return null;
  }
  const fadeIn = entry.fade_in_seconds === 0
    ? 1
    : clamp((seconds - entry.start_seconds) / entry.fade_in_seconds, 0, 1);
  const fadeOut = entry.fade_out_seconds === 0
    ? 1
    : clamp((entry.end_seconds - seconds) / entry.fade_out_seconds, 0, 1);
  const ease = (progress: number) => progress * progress * (3 - 2 * progress);
  return {movement, opacity: Math.min(ease(fadeIn), ease(fadeOut))};
};

export const getScheduledStoryState = (
  frame: number,
  fps: number,
  entries: readonly HighlightTimelineEntry[],
  annotations: readonly StoryAnnotation[],
): ScheduledStoryState | null => {
  const seconds = frame / fps;
  const entry = entries.find(
    (candidate) => seconds >= candidate.start_seconds && seconds < candidate.end_seconds,
  );
  if (entry == null) return null;
  const annotation = annotations.find((candidate) => candidate.id === entry.highlight_id);
  if (annotation == null) return null;
  const fadeIn = entry.fade_in_seconds === 0
    ? 1
    : clamp((seconds - entry.start_seconds) / entry.fade_in_seconds, 0, 1);
  const fadeOut = entry.fade_out_seconds === 0
    ? 1
    : clamp((entry.end_seconds - seconds) / entry.fade_out_seconds, 0, 1);
  const ease = (progress: number) => progress * progress * (3 - 2 * progress);
  return {annotation, opacity: Math.min(ease(fadeIn), ease(fadeOut))};
};

/** Return every active scheduled story moment. Scheduling normally keeps these non-overlapping. */
export const getScheduledHighlightStates = (
  frame: number,
  fps: number,
  entries: readonly HighlightTimelineEntry[],
  movements: readonly Movement[],
): ScheduledHighlightState[] => entries.flatMap((entry) => {
  const state = getScheduledHighlightState(frame, fps, [entry], movements);
  return state == null ? [] : [state];
});

export const getHorizontalBarValueLabelPlacement = (
  barEndX: number,
  gap = 12,
): {textAnchor: 'start'; x: number} => ({textAnchor: 'start', x: barEndX + gap});

export const getTimelinePositionForTimestamp = (
  timeline: readonly TimelineFrame[],
  timestamp: string,
): number => {
  if (timeline.length <= 1) {
    return 0;
  }

  const target = Date.parse(timestamp);
  const first = Date.parse(timeline[0]!.timestamp);
  const lastIndex = timeline.length - 1;
  const last = Date.parse(timeline[lastIndex]!.timestamp);
  if (target <= first) {
    return 0;
  }
  if (target >= last) {
    return lastIndex;
  }

  for (let index = 0; index < lastIndex; index += 1) {
    const lower = Date.parse(timeline[index]!.timestamp);
    const upper = Date.parse(timeline[index + 1]!.timestamp);
    if (target <= upper) {
      return index + (target - lower) / (upper - lower);
    }
  }

  return lastIndex;
};

export const getGlobalTimelinePosition = (
  frame: number,
  durationInFrames: number,
  pointCount: number,
): number => {
  if (pointCount <= 1 || durationInFrames <= 1) {
    return 0;
  }

  return clamp(frame / (durationInFrames - 1), 0, 1) * (pointCount - 1);
};

export const getTimelineValuesAtPosition = <T extends TimelineValue>(
  timeline: readonly TimelineFrame<T>[],
  position: number,
): T[] => {
  if (timeline.length === 0) {
    return [];
  }

  const lowerIndex = clamp(Math.floor(position), 0, timeline.length - 1);
  const upperIndex = Math.min(lowerIndex + 1, timeline.length - 1);
  const localProgress = clamp(position - lowerIndex, 0, 1);
  const lower = timeline[lowerIndex]!;
  const upper = timeline[upperIndex]!;

  return lower.values.map((datum, index) => ({
    ...datum,
    value: interpolate(localProgress, [0, 1], [datum.value, upper.values[index]!.value]),
  }));
};

/**
 * Gives horizontal bars a continuous rank position. Values remain the exact
 * timeline interpolation; only their visual row position moves between the
 * stable lower and upper frame rankings.
 */
export const getBarRaceValuesAtPosition = <T extends TimelineValue>(
  timeline: readonly TimelineFrame<T>[],
  position: number,
): BarRaceDatum<T>[] => {
  const values = getTimelineValuesAtPosition(timeline, position);
  if (timeline.length === 0) {
    return [];
  }
  const lowerIndex = clamp(Math.floor(position), 0, timeline.length - 1);
  const upperIndex = Math.min(lowerIndex + 1, timeline.length - 1);
  const localProgress = clamp(position - lowerIndex, 0, 1);
  const rank = (frameValues: readonly T[]): Map<string, number> => new Map(
    [...frameValues]
      .map((datum, sourceIndex) => ({datum, sourceIndex}))
      .sort((left, right) => right.datum.value - left.datum.value || left.sourceIndex - right.sourceIndex)
      .map(({datum}, rankIndex) => [datum.category, rankIndex] as const),
  );
  const lowerRanks = rank(timeline[lowerIndex]!.values);
  const upperRanks = rank(timeline[upperIndex]!.values);
  return values.map((datum, index) => ({
    ...datum,
    rankPosition: interpolate(localProgress, [0, 1], [
      lowerRanks.get(datum.category) ?? index,
      upperRanks.get(datum.category) ?? index,
    ]),
  }));
};

/** Uses the same timestamp-based evaluation for bar geometry, labels, and ranks. */
export const getBarRaceValuesAtTime = <T extends TimelineValue>(
  timeline: readonly TimelineFrame<T>[],
  currentTime: number,
  interpolationPolicy: InterpolationPolicy = 'hold_then_ease',
): BarRaceDatum<T>[] => {
  const evaluated = evaluateTimelineAtTime(timeline, currentTime, interpolationPolicy);
  if (timeline.length === 0) return [];
  const rank = (frameValues: readonly T[]): Map<string, number> => new Map(
    [...frameValues]
      .map((datum, sourceIndex) => ({datum, sourceIndex}))
      .sort((left, right) => right.datum.value - left.datum.value || left.sourceIndex - right.sourceIndex)
      .map(({datum}, rankIndex) => [datum.category, rankIndex] as const),
  );
  const lowerRanks = rank(timeline[evaluated.lowerIndex]!.values);
  const upperRanks = rank(timeline[evaluated.upperIndex]!.values);
  return evaluated.values.map((datum, index) => ({
    ...datum,
    rankPosition: lowerRanks.get(datum.category) === upperRanks.get(datum.category)
      ? lowerRanks.get(datum.category) ?? index
      : interpolate(evaluated.progress, [0, 1], [
        lowerRanks.get(datum.category) ?? index,
        upperRanks.get(datum.category) ?? index,
      ]),
  }));
};
