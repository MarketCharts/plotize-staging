import {interpolate} from 'remotion';
import {getCanonicalTemporalPosition, getTemporalDomain} from './temporal-progress';

export const TIMING_FRACTIONS = {
  lineEnd: 0.68,
  lineStart: 0.1,
  changeEnd: 0.94,
  changeStart: 0.78,
} as const;

export type AnimationTiming = {
  changeEndFrame: number;
  changeStartFrame: number;
  durationInFrames: number;
  lineEndFrame: number;
  lineStartFrame: number;
};

export type TimelineSegment = {
  fromIndex: number;
  progress: number;
  toIndex: number;
};

export type TimelineValue = {
  category: string;
  value: number;
};

export type TimelineFrame<T extends TimelineValue = TimelineValue> = {
  timestamp: string;
  values: readonly T[];
};

export type InterpolationPolicy = 'linear' | 'hold' | 'hold_then_ease';

export type EvaluatedTimeline<T extends TimelineValue = TimelineValue> = {
  lowerIndex: number;
  progress: number;
  timestamp: string;
  upperIndex: number;
  values: T[];
};

export const getAnimationTiming = (fps: number, durationSeconds: number): AnimationTiming => {
  const durationInFrames = Math.round(fps * durationSeconds);

  return {
    changeEndFrame: durationInFrames * TIMING_FRACTIONS.changeEnd,
    changeStartFrame: durationInFrames * TIMING_FRACTIONS.changeStart,
    durationInFrames,
    lineEndFrame: durationInFrames * TIMING_FRACTIONS.lineEnd,
    lineStartFrame: durationInFrames * TIMING_FRACTIONS.lineStart,
  };
};

export const getFrameProgress = (frame: number, startFrame: number, endFrame: number): number => {
  if (endFrame <= startFrame) {
    return frame >= endFrame ? 1 : 0;
  }

  return interpolate(frame, [startFrame, endFrame], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
};

export const getMarkerProgress = (lineProgress: number, position: number): number => {
  const revealStart = Math.min(1, Math.max(0, position) + 0.02);
  const revealEnd = Math.min(1, revealStart + 0.08);

  if (revealStart === revealEnd) {
    return lineProgress >= revealEnd ? 1 : 0;
  }

  return getFrameProgress(lineProgress, revealStart, revealEnd);
};

export const getHighlightZoneProgress = (lineProgress: number, endPosition: number): number => {
  return getMarkerProgress(lineProgress, endPosition);
};

export const getTimelineSegment = (
  frame: number,
  startFrame: number,
  endFrame: number,
  pointCount: number,
): TimelineSegment => {
  if (pointCount <= 1 || frame <= startFrame) {
    return {fromIndex: 0, toIndex: 0, progress: 0};
  }

  const finalIndex = pointCount - 1;
  if (frame >= endFrame) {
    return {fromIndex: finalIndex, toIndex: finalIndex, progress: 1};
  }

  const overallProgress = getFrameProgress(frame, startFrame, endFrame);
  const segmentPosition = overallProgress * finalIndex;
  const fromIndex = Math.min(Math.floor(segmentPosition), finalIndex - 1);

  return {
    fromIndex,
    toIndex: fromIndex + 1,
    progress: segmentPosition - fromIndex,
  };
};

export const getAnimatedTimelineState = <T extends TimelineValue>(
  timeline: readonly TimelineFrame<T>[],
  fallback: readonly T[],
  frame: number,
  durationInFrames: number,
): {timestamp: string | null; values: T[]} => {
  if (timeline.length === 0) {
    return {timestamp: null, values: [...fallback]};
  }

  const currentTime = getTimelineCurrentTime(timeline, frame, durationInFrames);
  const evaluated = evaluateTimelineAtTime(timeline, currentTime, 'hold_then_ease');
  return {timestamp: evaluated.timestamp, values: evaluated.values};
};

const median = (values: readonly number[]): number => {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((left, right) => left - right);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0
    ? (sorted[middle - 1]! + sorted[middle]!) / 2
    : sorted[middle]!;
};

const smoothstep = (progress: number): number => {
  const clamped = Math.min(Math.max(progress, 0), 1);
  return clamped * clamped * (3 - 2 * clamped);
};

export const getTimelineCurrentTime = (
  timeline: readonly TimelineFrame[],
  frame: number,
  durationInFrames: number,
): number => {
  const domain = getTemporalDomain(timeline.map((entry) => entry.timestamp));
  if (domain == null) return Number.NaN;
  return getCanonicalTemporalPosition(domain, frame, durationInFrames).timestamp;
};

const getMedianInterval = (timeline: readonly TimelineFrame[]): number => median(
  timeline
    .slice(1)
    .map((entry, index) => Date.parse(entry.timestamp) - Date.parse(timeline[index]!.timestamp))
    .filter((interval) => Number.isFinite(interval) && interval > 0),
);

/**
 * Evaluates the prepared category timeline at a real UTC time. The timeline is
 * never rewritten: ordinary gaps are linear, while unusually long gaps retain
 * the prior observation until a bounded transition near the next observation.
 */
export const evaluateTimelineAtTime = <T extends TimelineValue>(
  timeline: readonly TimelineFrame<T>[],
  currentTime: number,
  interpolationPolicy: InterpolationPolicy = 'linear',
): EvaluatedTimeline<T> => {
  return createTimelineSampler(timeline, interpolationPolicy)(currentTime);
};

/** Compile immutable timestamp/cadence data once for repeated frame sampling. */
export const createTimelineSampler = <T extends TimelineValue>(
  timeline: readonly TimelineFrame<T>[],
  interpolationPolicy: InterpolationPolicy = 'linear',
): ((currentTime: number) => EvaluatedTimeline<T>) => {
  const timestamps = timeline.map((entry) => Date.parse(entry.timestamp));
  const medianInterval = interpolationPolicy === 'hold_then_ease' ? getMedianInterval(timeline) : 0;
  return (currentTime) => {
  if (timeline.length === 0) {
    return {lowerIndex: 0, progress: 0, timestamp: new Date(0).toISOString(), upperIndex: 0, values: []};
  }

  const firstTime = timestamps[0]!;
  const lastIndex = timeline.length - 1;
  const lastTime = timestamps[lastIndex]!;
  if (currentTime <= firstTime || timeline.length === 1) {
    return {lowerIndex: 0, progress: 0, timestamp: timeline[0]!.timestamp, upperIndex: 0, values: [...timeline[0]!.values]};
  }
  if (currentTime >= lastTime) {
    return {lowerIndex: lastIndex, progress: 1, timestamp: timeline[lastIndex]!.timestamp, upperIndex: lastIndex, values: [...timeline[lastIndex]!.values]};
  }

  let left = 0;
  let right = lastIndex;
  while (left < right) {
    const middle = Math.ceil((left + right) / 2);
    if (timestamps[middle]! <= currentTime) left = middle;
    else right = middle - 1;
  }
  const lowerIndex = left;
  const upperIndex = lowerIndex + 1;
  const lowerTime = timestamps[lowerIndex]!;
  const upperTime = timestamps[upperIndex]!;
  const interval = upperTime - lowerTime;
  const linearProgress = interval <= 0 ? 1 : (currentTime - lowerTime) / interval;
  const isLongGap = medianInterval > 0 && interval > medianInterval * 4;
  const transitionWindow = Math.min(interval / 2, Math.max(medianInterval * 2, 1_000));
  const transitionStart = upperTime - transitionWindow;
  const progress = interpolationPolicy === 'hold'
    ? 0
    : interpolationPolicy === 'hold_then_ease' && isLongGap
      ? currentTime <= transitionStart ? 0 : smoothstep((currentTime - transitionStart) / transitionWindow)
      : Math.min(Math.max(linearProgress, 0), 1);
  const lower = timeline[lowerIndex]!;
  const upper = timeline[upperIndex]!;

  return {
    lowerIndex,
    progress,
    timestamp: new Date(currentTime).toISOString(),
    upperIndex,
    values: lower.values.map((datum, index) => {
      const nextValue = upper.values[index]?.value ?? Number.NaN;
      if (!Number.isFinite(nextValue)) return {...datum};
      return {...datum, value: datum.value + (nextValue - datum.value) * progress};
    }),
  };
  };
};
