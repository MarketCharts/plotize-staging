import type {PricePoint, VideoInput} from './video-input';

export type ChartBounds = {
  x: number;
  y: number;
  width: number;
  height: number;
};

export type TimeDomain = {
  start: number;
  end: number;
};

export type FollowAndExpandState = {
  currentTime: number;
  endpointScreenRatio: number;
  followStartTime: number;
  initialWindowDuration: number;
  isFollowing: boolean;
  visibleDomainEnd: number;
  visibleDomainStart: number;
};

export type RevealingVisibleDomain = {
  endpointScreenRatio: number;
  finalDomainEnd: number;
  visibleDomain: TimeDomain;
};

const clamp = (value: number, minimum: number, maximum: number): number => (
  Math.min(Math.max(value, minimum), maximum)
);

const median = (values: readonly number[]): number => {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((left, right) => left - right);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0
    ? (sorted[middle - 1]! + sorted[middle]!) / 2
    : sorted[middle]!;
};

/** Selects a small, cadence-aware initial viewport with at least two intervals. */
export const getInitialFollowWindow = (points: readonly PricePoint[]): number => {
  if (points.length < 2) return 0;
  const timestamps = points.map((point) => Date.parse(point.timestamp)).sort((a, b) => a - b);
  const totalSpan = timestamps.at(-1)! - timestamps[0]!;
  if (totalSpan <= 0) return 0;
  const interval = median(
    timestamps.slice(1).map((timestamp, index) => timestamp - timestamps[index]!).filter((value) => value > 0),
  );
  if (interval <= 0) return Math.min(totalSpan, Math.max(1, totalSpan / 2));

  const hour = 60 * 60 * 1000;
  const day = 24 * hour;
  const targetIntervals = interval <= hour
    ? 6
    : interval <= 2 * day
      ? 10
      : interval <= 45 * day
        ? 4
        : 3;
  return Math.min(totalSpan, Math.max(interval * 2, interval * targetIntervals));
};

/**
 * Calculates the sole visible x-domain for a line animation. Before following
 * starts the domain is fixed; afterwards only its end grows enough to keep the
 * continuous endpoint at the requested screen ratio.
 */
export const calculateFollowAndExpandState = ({
  currentTime,
  firstTimestamp,
  lastTimestamp,
  initialWindowDuration,
  followThreshold = 0.78,
}: {
  currentTime: number;
  firstTimestamp: number;
  lastTimestamp: number;
  initialWindowDuration: number;
  followThreshold?: number;
}): FollowAndExpandState => {
  const totalSpan = lastTimestamp - firstTimestamp;
  if (totalSpan <= 0) {
    return {
      currentTime: firstTimestamp,
      endpointScreenRatio: 0.5,
      followStartTime: firstTimestamp,
      initialWindowDuration: 0,
      isFollowing: false,
      visibleDomainStart: firstTimestamp,
      visibleDomainEnd: lastTimestamp,
    };
  }
  const threshold = clamp(followThreshold, 0.65, 0.9);
  const window = clamp(initialWindowDuration, Math.min(totalSpan, 1), totalSpan);
  const boundedCurrentTime = clamp(currentTime, firstTimestamp, lastTimestamp);
  const initialDomainEnd = Math.min(lastTimestamp, firstTimestamp + window);
  const followStartTime = firstTimestamp + threshold * (initialDomainEnd - firstTimestamp);
  const isFollowing = boundedCurrentTime > followStartTime + 1e-6;
  const visibleDomainEnd = isFollowing
    ? Math.max(initialDomainEnd, firstTimestamp + (boundedCurrentTime - firstTimestamp) / threshold)
    : initialDomainEnd;
  const endpointScreenRatio = (boundedCurrentTime - firstTimestamp) /
    Math.max(visibleDomainEnd - firstTimestamp, 1);
  if (isFollowing && endpointScreenRatio > threshold + 0.001) {
    throw new Error('Follow-and-expand endpoint exceeded its configured threshold');
  }
  return {
    currentTime: boundedCurrentTime,
    endpointScreenRatio,
    followStartTime,
    initialWindowDuration: window,
    isFollowing,
    visibleDomainStart: firstTimestamp,
    visibleDomainEnd,
  };
};

export const getCurrentTime = (domain: TimeDomain, progress: number): number => (
  domain.start + clamp(progress, 0, 1) * (domain.end - domain.start)
);

/**
 * Keeps the revealed endpoint at a fixed visual position while preserving room
 * for its label. The domain may extend beyond the last observed timestamp, but
 * no data or tick beyond the current timestamp is exposed.
 */
export const getRevealingVisibleDomain = (
  domain: TimeDomain,
  currentTime: number,
  endpointScreenRatio = 0.75,
  minimumVisibleSpan = 0,
): RevealingVisibleDomain => {
  const totalSpan = domain.end - domain.start;
  if (!Number.isFinite(totalSpan) || totalSpan <= 0) {
    return {
      endpointScreenRatio: 0.5,
      finalDomainEnd: domain.end,
      visibleDomain: {...domain},
    };
  }
  const ratio = clamp(endpointScreenRatio, 0.65, 0.9);
  const boundedCurrentTime = clamp(currentTime, domain.start, domain.end);
  const finalDomainEnd = domain.start + totalSpan / ratio;
  const initialDomainEnd = minimumVisibleSpan > 0
    ? domain.start + clamp(minimumVisibleSpan, 1, totalSpan)
    : domain.start;
  const visibleEnd = Math.min(
    Math.max(
      initialDomainEnd,
      domain.start + (boundedCurrentTime - domain.start) / ratio,
    ),
    finalDomainEnd,
  );
  return {
    endpointScreenRatio: (boundedCurrentTime - domain.start) / Math.max(visibleEnd - domain.start, 1),
    finalDomainEnd,
    visibleDomain: {start: domain.start, end: visibleEnd},
  };
};

/**
 * Backward-compatible wrapper. New line rendering should use
 * calculateFollowAndExpandState() so every layer shares its current time.
 */
export const getFollowAndExpandDomain = (
  domain: TimeDomain,
  progress: number,
  endpointThreshold = 0.78,
  initialFraction = 0.25,
): TimeDomain => {
  const state = calculateFollowAndExpandState({
    currentTime: getCurrentTime(domain, progress),
    firstTimestamp: domain.start,
    lastTimestamp: domain.end,
    initialWindowDuration: (domain.end - domain.start) * initialFraction,
    followThreshold: endpointThreshold,
  });
  return {start: state.visibleDomainStart, end: state.visibleDomainEnd};
};

/** Includes an interpolated endpoint so sparse source data moves continuously. */
export const getPointsThroughTime = (
  points: readonly PricePoint[],
  currentTime: number,
): PricePoint[] => {
  if (points.length === 0) return [];
  const visible = points.filter((point) => Date.parse(point.timestamp) <= currentTime);
  const nextIndex = points.findIndex((point) => Date.parse(point.timestamp) > currentTime);
  if (nextIndex <= 0 || visible.length === 0) return visible;
  const lower = points[nextIndex - 1]!;
  const upper = points[nextIndex]!;
  const lowerTime = Date.parse(lower.timestamp);
  const upperTime = Date.parse(upper.timestamp);
  if (!Number.isFinite(lowerTime) || !Number.isFinite(upperTime) || upperTime <= lowerTime) {
    return visible;
  }
  const localProgress = (currentTime - lowerTime) / (upperTime - lowerTime);
  if (!Number.isFinite(localProgress)) return visible;
  if (localProgress <= 0) return visible;
  return [...visible, {
    timestamp: new Date(currentTime).toISOString(),
    value: lower.value + (upper.value - lower.value) * localProgress,
  }];
};

export type ValueDomain = {
  minimum: number;
  maximum: number;
};

export type UpwardAxisScale = {minimum: number; padding: number};

/** Standard probability bounds describe the unit, not a fixed presentation scale. */
export const isDynamicValueAxisEnabled = (
  enabled: boolean,
  unit: VideoInput['unit'],
  axes?: {y_min: number | null; y_max: number | null},
): boolean => enabled && (
  axes == null || axes.y_min == null && axes.y_max == null
  || unit === 'probability' && axes.y_min === 0 && axes.y_max === 1
);

/** Race Top-N always contains the canonical leader, so its maximum equals the
 * maximum of the eligible categories. Keep those categories available through
 * the complete timeline so an entrant's new high is included without rank lag.
 */
export const createBarValueAxisEvaluator = (
  chartSpec: NonNullable<VideoInput['chart_spec']>,
  enabled: boolean,
  staticDomain: ValueDomain,
  resolvedScale?: UpwardAxisScale | null,
) => {
  const curves = chartSpec.bar_data.map((datum) => chartSpec.category_timeline.map((state) => ({
    timestamp: state.timestamp,
    value: state.values.find((item) => item.category === datum.category)!.value,
  })));
  const axis = createUpwardAxisEvaluator(curves, resolvedScale);
  const dynamic = chartSpec.category_timeline.length > 1
    && isDynamicValueAxisEnabled(enabled, chartSpec.unit, chartSpec.axes);
  return {
    dynamic,
    scale: axis.scale,
    evaluate: (timestamp: number | null): ValueDomain => dynamic && timestamp != null
      ? axis.evaluate(timestamp) : staticDomain,
  };
};

/** Resolve fixed headroom from the initial state, keeping zero/negative baselines. */
export const resolveUpwardAxisScale = (
  initialValues: readonly number[], allValues: readonly number[],
): UpwardAxisScale => {
  let high = 0;
  let low = 0;
  let minimum = 0;
  for (const value of initialValues) { high = Math.max(high, value); low = Math.min(low, value); }
  const headroom = Math.max(Math.abs(high), Math.abs(low), high - low) * 0.1 || 0.1;
  const initialHigh = initialValues.length ? Math.max(...initialValues) : 0;
  const padding = headroom + Math.max(0, -initialHigh);
  for (const value of allValues) minimum = Math.min(minimum, value);
  return {minimum: minimum < 0 ? minimum - padding : 0, padding};
};

/** Precompute prefix maxima, then evaluate by source timestamp in any frame order.
 * Linear timestamp interpolation makes record-high expansion continuous without
 * easing/delaying the data clock or allowing the axis to clip a new high.
 */
export const createUpwardAxisEvaluator = (
  series: readonly (readonly PricePoint[])[],
  resolvedScale?: UpwardAxisScale | null,
): {scale: UpwardAxisScale; evaluate: (timestamp: number) => ValueDomain} => {
  const curves = series.filter((points) => points.length > 0).map((points) => {
    const sorted = [...points].sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
    let high = Number.NEGATIVE_INFINITY;
    return sorted.map((point) => ({time: Date.parse(point.timestamp), value: point.value, high: high = Math.max(high, point.value)}));
  });
  const start = Math.min(...curves.map((curve) => curve[0]!.time));
  const initialValues = curves.flatMap((curve) => curve[0]!.time === start ? [curve[0]!.value] : []);
  const scale = resolvedScale ?? resolveUpwardAxisScale(initialValues, curves.flatMap((curve) => curve.map((point) => point.value)));
  return {scale, evaluate: (timestamp) => {
    let runningMaximum = Number.NEGATIVE_INFINITY;
    for (const curve of curves) {
      if (timestamp < curve[0]!.time) continue;
      let left = 0;
      let right = curve.length;
      while (left < right) {
        const middle = Math.floor((left + right) / 2);
        if (curve[middle]!.time <= timestamp) left = middle + 1;
        else right = middle;
      }
      const lower = curve[Math.max(0, left - 1)]!;
      const upper = curve[Math.min(left, curve.length - 1)]!;
      const ratio = upper.time === lower.time ? 0 : (timestamp - lower.time) / (upper.time - lower.time);
      runningMaximum = Math.max(runningMaximum, lower.high, lower.value + (upper.value - lower.value) * ratio);
    }
    const initialMaximum = initialValues.length ? Math.max(...initialValues) : 0;
    return {minimum: scale.minimum, maximum: (Number.isFinite(runningMaximum) ? runningMaximum : initialMaximum) + scale.padding};
  }};
};

export const getTicksWithinDomain = (domain: ValueDomain): number[] => {
  const rawStep = (domain.maximum - domain.minimum) / 4;
  if (!Number.isFinite(rawStep) || rawStep <= 0) return [];
  const base = 10 ** Math.floor(Math.log10(rawStep));
  const step = NICE_FACTORS.map((factor) => factor * base).find((value) => value >= rawStep)!;
  const values: number[] = [];
  for (let index = Math.ceil(domain.minimum / step); index <= Math.floor(domain.maximum / step); index++) {
    values.push(roundToStepPrecision(index * step, step));
  }
  return values;
};

export type ChartCoordinate = {
  x: number;
  y: number;
};

export type NiceTicks = {
  maximum: number;
  minimum: number;
  values: number[];
};

const NICE_FACTORS = [1, 2, 2.5, 5, 10] as const;

const roundToStepPrecision = (value: number, step: number): number => {
  const precision = Math.max(0, -Math.floor(Math.log10(step)) + (step % 1 === 0 ? 0 : 1));
  const multiplier = 10 ** precision;
  return Math.round(value * multiplier) / multiplier;
};

export const getNiceTicks = (minimum: number, maximum: number, maximumTickCount = 5): NiceTicks => {
  const range = maximum - minimum;
  if (!Number.isFinite(range) || range <= 0 || maximumTickCount < 2) {
    return {minimum, maximum, values: [minimum, maximum]};
  }

  const rawStep = range / (maximumTickCount - 1);
  const base = 10 ** Math.floor(Math.log10(rawStep));
  const candidateSteps = NICE_FACTORS
    .map((factor) => factor * base)
    .filter((candidate) => candidate >= rawStep);
  const step = candidateSteps.find((candidate) => {
    const lower = Math.floor(minimum / candidate) * candidate;
    const upper = Math.ceil(maximum / candidate) * candidate;
    return Math.round((upper - lower) / candidate) + 1 <= maximumTickCount;
  }) ?? candidateSteps.at(-1)!;
  const niceMinimum = roundToStepPrecision(Math.floor(minimum / step) * step, step);
  const niceMaximum = roundToStepPrecision(Math.ceil(maximum / step) * step, step);
  const values: number[] = [];

  for (let value = niceMinimum; value <= niceMaximum + step / 1_000_000; value += step) {
    values.push(roundToStepPrecision(value, step));
  }

  return {minimum: niceMinimum, maximum: niceMaximum, values};
};

export const getTimeDomain = (points: readonly PricePoint[]): TimeDomain => {
  let start = Number.POSITIVE_INFINITY;
  let end = Number.NEGATIVE_INFINITY;
  for (const point of points) {
    const timestamp = Date.parse(point.timestamp);
    if (!Number.isFinite(timestamp)) continue;
    start = Math.min(start, timestamp);
    end = Math.max(end, timestamp);
  }
  return Number.isFinite(start) && Number.isFinite(end)
    ? {start, end}
    : {start: 0, end: 0};
};

export const mapTimestampToX = (
  timestamp: string | number,
  domain: TimeDomain,
  bounds: ChartBounds,
): number => {
  if (domain.start === domain.end) {
    return bounds.x + bounds.width / 2;
  }

  const time = typeof timestamp === 'number' ? timestamp : Date.parse(timestamp);
  const progress = (time - domain.start) / (domain.end - domain.start);
  return bounds.x + progress * bounds.width;
};

export const mapProbabilityToY = (value: number, bounds: ChartBounds): number => {
  return bounds.y + (1 - value) * bounds.height;
};

export const getValueDomain = (
  points: readonly PricePoint[],
  unit: VideoInput['unit'],
): ValueDomain => {
  if (unit === 'probability') {
    return {minimum: 0, maximum: 1};
  }

  let minimum = Number.POSITIVE_INFINITY;
  let maximum = Number.NEGATIVE_INFINITY;
  for (const point of points) {
    if (!Number.isFinite(point.value)) continue;
    minimum = Math.min(minimum, point.value);
    maximum = Math.max(maximum, point.value);
  }
  if (!Number.isFinite(minimum) || !Number.isFinite(maximum)) {
    return {minimum: 0, maximum: 1};
  }
  if (minimum !== maximum) {
    return {minimum, maximum};
  }

  const padding = Math.abs(minimum) * 0.1 || 1;
  return {minimum: minimum - padding, maximum: maximum + padding};
};

export const mapValueToY = (
  value: number,
  domain: ValueDomain,
  bounds: ChartBounds,
): number => {
  if (domain.minimum === domain.maximum) {
    return bounds.y + bounds.height / 2;
  }

  const progress = (value - domain.minimum) / (domain.maximum - domain.minimum);
  return bounds.y + (1 - progress) * bounds.height;
};

export const pointsToSvgPath = (coordinates: readonly ChartCoordinate[]): string => {
  return coordinates
    .map((coordinate, index) => `${index === 0 ? 'M' : 'L'} ${coordinate.x} ${coordinate.y}`)
    .join(' ');
};
