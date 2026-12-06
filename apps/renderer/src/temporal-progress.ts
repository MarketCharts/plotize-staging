/**
 * The renderer's single source of truth for temporal data progression.
 *
 * A frame maps to display time, then back to its source timestamp. Geometry
 * and timing share the optional mapping resolved by Python.
 */
export type TemporalDomain = {
  end: number;
  start: number;
};

export type CanonicalTemporalPosition = {
  domain: TemporalDomain;
  progress: number;
  timestamp: number;
};

export type TemporalAxisMapping = {
  source: readonly number[];
  display: readonly number[];
};

const projectAxis = (time: number, input: readonly number[], output: readonly number[]): number => {
  let first = 0;
  let last = input.length - 1;
  while (last - first > 1) {
    const middle = Math.floor((first + last) / 2);
    if (time < input[middle]!) last = middle;
    else first = middle;
  }
  if (time === input[first]) return output[first]!;
  if (time === input[last]) return output[last]!;
  return output[first]! + (time - input[first]!) / (input[last]! - input[first]!)
    * (output[last]! - output[first]!);
};

export const toDisplayTime = (time: number, axis?: TemporalAxisMapping | null): number =>
  axis ? projectAxis(time, axis.source, axis.display) : time;

export const toSourceTime = (time: number, axis?: TemporalAxisMapping | null): number =>
  axis ? projectAxis(time, axis.display, axis.source) : time;

const clamp = (value: number, minimum: number, maximum: number): number => (
  Math.min(Math.max(value, minimum), maximum)
);

/** Line reveal ends one second before the configured end, even for legacy props. */
export const getLineRevealFrameCount = (fps: number, durationSeconds: number): number => {
  const totalFrames = Math.round(fps * durationSeconds);
  const pauseFrames = Math.round(fps * Math.min(1, durationSeconds * 0.1));
  return Math.max(1, Math.min(totalFrames, totalFrames - pauseFrames + 1));
};

export const getDataTimelineFrameCount = (
  fps: number,
  durationSeconds: number,
  dataTimelineSeconds: number | null | undefined,
): number => Math.max(1, Math.round((dataTimelineSeconds ?? durationSeconds) * fps));

export const getTemporalDomain = (timestamps: readonly string[]): TemporalDomain | null => {
  const values = timestamps.map((timestamp) => Date.parse(timestamp)).filter(Number.isFinite);
  if (values.length === 0) return null;
  return {start: Math.min(...values), end: Math.max(...values)};
};

export const getCanonicalFrameProgress = (frame: number, durationInFrames: number): number => {
  const finalFrame = Math.max(0, durationInFrames - 1);
  return finalFrame === 0 ? 1 : clamp(frame / finalFrame, 0, 1);
};

export const getCanonicalTimestamp = (domain: TemporalDomain, progress: number): number => (
  domain.start + clamp(progress, 0, 1) * (domain.end - domain.start)
);

export const getCanonicalTemporalPosition = (
  domain: TemporalDomain,
  frame: number,
  durationInFrames: number,
  axis?: TemporalAxisMapping | null,
): CanonicalTemporalPosition => {
  const progress = getCanonicalFrameProgress(frame, durationInFrames);
  const displayDomain = {start: toDisplayTime(domain.start, axis), end: toDisplayTime(domain.end, axis)};
  const time = toSourceTime(getCanonicalTimestamp(displayDomain, progress), axis);
  return {domain, progress, timestamp: axis ? Math.round(time) : time};
};

export const getCanonicalFrameForTimestamp = (
  domain: TemporalDomain,
  timestamp: number,
  durationInFrames: number,
  axis?: TemporalAxisMapping | null,
): number => {
  const finalFrame = Math.max(0, durationInFrames - 1);
  if (domain.end <= domain.start || finalFrame === 0) return 0;
  const start = toDisplayTime(domain.start, axis);
  const end = toDisplayTime(domain.end, axis);
  return clamp((toDisplayTime(timestamp, axis) - start) / (end - start), 0, 1) * finalFrame;
};
