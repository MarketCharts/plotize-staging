import {createTimelineSampler} from './animation';
import {getCanonicalTemporalPosition, getTemporalDomain, type TemporalAxisMapping} from './temporal-progress';
import type {CategoryTimelineFrame} from './video-input';

export type TemporalChartValue = {
  category: string;
  value: number;
};

export type TemporalChartTrace = {
  currentTime: number;
  frame: number;
  globalProgress: number;
  interpolationRatio: number;
  lowerIndex: number;
  nextTimestamp: string | null;
  nextValue: number | null;
  previousTimestamp: string | null;
  previousValue: number | null;
  renderedValue: number;
  smoothingFrames: number;
  targetValue: number;
  upperIndex: number;
};

export type TemporalChartState = {
  currentTime: number | null;
  rankedValues: Array<TemporalChartValue & {rankPosition: number; targetRankPosition: number}>;
  timestamp: string | null;
  targetValues: TemporalChartValue[];
  traces: Record<string, TemporalChartTrace>;
  values: TemporalChartValue[];
};

export type TemporalChartStateEvaluator = {
  evaluate: (frame: number) => TemporalChartState;
};

/** Ordinary bars keep fixed ID-bound slots; only race mode animates ranks. */
export const getBarPresentationValues = (
  categories: readonly TemporalChartValue[],
  state: TemporalChartState,
  raceEnabled: boolean,
): TemporalChartState['rankedValues'] => {
  if (raceEnabled && state.rankedValues.length > 0) return state.rankedValues;
  const currentValues = new Map(state.values.map((value) => [value.category, value.value]));
  return categories.map((datum, index) => ({
    ...datum,
    value: currentValues.get(datum.category) ?? datum.value,
    rankPosition: index,
    targetRankPosition: index,
  }));
};

export const selectTopRankedValues = <T extends {targetRankPosition: number}>(
  values: readonly T[],
  topN: number,
): T[] => values
  .filter((value) => value.targetRankPosition < Math.max(1, topN))
  .sort((left, right) => left.targetRankPosition - right.targetRankPosition);

/** Keep entering race bars inside the precomputed visible slot lane. */
export const getBarSlotPosition = (position: number, slotCount: number): number => Math.min(Math.max(position, 0), Math.max(0, slotCount - 1));

const clamp = (value: number, minimum: number, maximum: number): number => Math.min(Math.max(value, minimum), maximum);

/** A bounded 250ms presentation window; it never changes the data clock. */
export const getPresentationSmoothingFrameCount = (fps: number): number => Math.max(
  1,
  Math.ceil(fps * 0.15),
  Math.min(Math.round(fps * 0.25), Math.floor(fps * 0.4)),
);

/** A slower visual-only rank transition; canonical timestamps and values are unchanged. */
export const getRankTransitionFrameCount = (fps: number): number => Math.max(2, Math.round(fps * 0.8));

const rankTransitionWeight = (index: number, count: number): number => {
  const phase = (index + 1) / (count + 1);
  return 0.5 - 0.5 * Math.cos(2 * Math.PI * phase);
};

const normalizeTimeline = (timeline: readonly CategoryTimelineFrame[]): CategoryTimelineFrame[] => {
  const byTimestamp = new Map<number, CategoryTimelineFrame>();
  for (const frame of timeline) {
    const timestamp = Date.parse(frame.timestamp);
    if (Number.isFinite(timestamp)) {
      // The latest supplied frame is authoritative if a caller bypasses schema validation.
      byTimestamp.set(timestamp, frame);
    }
  }
  return [...byTimestamp.entries()]
    .sort(([left], [right]) => left - right)
    .map(([, frame]) => frame);
};

const rankValues = (values: readonly TemporalChartValue[]): Map<string, number> => new Map(
  values
    .map((value, sourceIndex) => ({value, sourceIndex}))
    .sort((left, right) => right.value.value - left.value.value || left.sourceIndex - right.sourceIndex)
    .map(({value}, rankPosition) => [value.category, rankPosition]),
);

/**
 * Builds category state by sampling the prepared union/carry-forward timeline
 * at the canonical renderer timestamp. No category-specific timing, holds, or
 * easing can alter the represented source time.
 */
export const createTemporalChartStateEvaluator = (
  timeline: readonly CategoryTimelineFrame[],
  fps: number,
  durationInFrames: number,
  axis?: TemporalAxisMapping | null,
): TemporalChartStateEvaluator => {
  const normalized = normalizeTimeline(timeline);
  const domain = getTemporalDomain(normalized.map((entry) => entry.timestamp));
  if (normalized.length === 0 || domain == null) {
    return {evaluate: () => ({currentTime: null, rankedValues: [], targetValues: [], timestamp: null, traces: {}, values: []})};
  }
  const smoothingFrames = getPresentationSmoothingFrameCount(fps);
  const rankTransitionFrames = getRankTransitionFrameCount(fps);
  const rankTransitionLead = Math.floor(rankTransitionFrames / 2);
  const sampleTimeline = createTimelineSampler(normalized, 'linear');
  // Adjacent frames share smoothing/rank samples. Bound memory for long videos.
  const samples = new Map<number, ReturnType<typeof sampleTimeline>>();
  const ranks = new Map<number, Map<string, number>>();
  const sampleFrame = (frame: number) => {
    const key = clamp(frame, 0, Math.max(0, durationInFrames - 1));
    let sample = samples.get(key);
    if (sample == null) {
      sample = sampleTimeline(getCanonicalTemporalPosition(domain, key, durationInFrames, axis).timestamp);
      if (samples.size >= 128) { const oldest = samples.keys().next().value!; samples.delete(oldest); ranks.delete(oldest); }
      samples.set(key, sample);
    }
    return sample;
  };
  const sampleRanks = (frame: number) => {
    const key = clamp(frame, 0, Math.max(0, durationInFrames - 1));
    const values = sampleFrame(key).values;
    let result = ranks.get(key);
    if (result == null) { result = rankValues(values); ranks.set(key, result); }
    return result;
  };

  return {
    evaluate: (inputFrame: number): TemporalChartState => {
      const position = getCanonicalTemporalPosition(domain, inputFrame, durationInFrames, axis);
      const sampled = sampleFrame(inputFrame);
      const targetValues = sampled.values.map((value) => ({...value}));
      const presentationSamples = Array.from({length: smoothingFrames}, (_, offset) => {
        return sampleFrame(inputFrame - offset).values;
      });
      const weightTotal = presentationSamples.reduce((sum, _, index) => sum + (smoothingFrames - index) ** 2, 0);
      const values = targetValues.map((target, valueIndex) => ({
        ...target,
        value: presentationSamples.reduce(
          (sum, values, sampleIndex) => sum + values[valueIndex]!.value * (smoothingFrames - sampleIndex) ** 2,
          0,
        ) / weightTotal,
      }));
      const lower = normalized[sampled.lowerIndex]!;
      const upper = normalized[sampled.upperIndex]!;
      const traces = Object.fromEntries(targetValues.map((target, index) => [target.category, {
        currentTime: position.timestamp,
        frame: clamp(inputFrame, 0, Math.max(0, durationInFrames - 1)),
        globalProgress: position.progress,
        interpolationRatio: sampled.progress,
        lowerIndex: sampled.lowerIndex,
        nextTimestamp: sampled.upperIndex === sampled.lowerIndex ? null : upper.timestamp,
        nextValue: sampled.upperIndex === sampled.lowerIndex ? null : upper.values[index]?.value ?? null,
        previousTimestamp: lower.timestamp,
        previousValue: lower.values[index]?.value ?? null,
        renderedValue: values[index]!.value,
        smoothingFrames,
        targetValue: target.value,
        upperIndex: sampled.upperIndex,
      }]));
      const rankPositions = sampleRanks(inputFrame);
      const presentationRanks = Array.from({length: rankTransitionFrames}, (_, sampleIndex) => {
        return sampleRanks(inputFrame + sampleIndex - rankTransitionLead);
      });
      const rankWeightTotal = presentationRanks.reduce(
        (sum, _, sampleIndex) => sum + rankTransitionWeight(sampleIndex, rankTransitionFrames),
        0,
      );
      const rankedValues = values.map((value, sourceIndex) => ({
        ...value,
        rankPosition: presentationRanks.reduce(
          (sum, ranks, sampleIndex) => sum
            + (ranks.get(value.category) ?? sourceIndex) * rankTransitionWeight(sampleIndex, rankTransitionFrames),
          0,
        ) / rankWeightTotal,
        targetRankPosition: rankPositions.get(value.category) ?? sourceIndex,
      }));
      return {
        currentTime: position.timestamp,
        rankedValues,
        timestamp: new Date(position.timestamp).toISOString(),
        targetValues,
        traces,
        values,
      };
    },
  };
};

/** Convenience helper for tests and non-React callers. */
export const evaluateTemporalChartState = (
  timeline: readonly CategoryTimelineFrame[],
  fps: number,
  durationInFrames: number,
  frame: number,
): TemporalChartState => createTemporalChartStateEvaluator(timeline, fps, durationInFrames).evaluate(frame);
