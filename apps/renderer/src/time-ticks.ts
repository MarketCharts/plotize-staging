import type {TimeDomain} from './chart-coordinates';

export type TemporalGranularity = 'hour' | 'day' | 'week' | 'month' | 'quarter' | 'year';

export type TemporalTick = {
  key: string;
  label: string;
  timestamp: number;
};

export type TickTimeUnit = 'hour' | 'day' | 'week' | 'month' | 'year';

export type NaturalTimeInterval = {
  interval: number;
  unit: TickTimeUnit;
};

export type TimeTickFormatter = 'hour' | 'hour-date' | 'short-date' | 'long-date' | 'month-year' | 'year';

/** An immutable calendar tick plan. It is created once per chart phase. */
export type TimeTickPlan = {
  formatter: TimeTickFormatter;
  interval: number;
  maximumVisibleLabels: number;
  /** The duration used to choose the interval, separate from the tick range. */
  planningSpan: number;
  targetLabelCount: number;
  ticks: TemporalTick[];
  unit: TickTimeUnit;
};

export type RevealingTickPlans = {
  initialPlan: TimeTickPlan;
  optimalPlan: TimeTickPlan;
  switchProgress: number;
};

const clamp = (value: number, minimum: number, maximum: number): number => (
  Math.min(Math.max(value, minimum), maximum)
);
const pad = (value: number): string => String(value).padStart(2, '0');
const monthName = (date: Date): string => new Intl.DateTimeFormat('en-US', {month: 'short', timeZone: 'UTC'}).format(date);

const HOUR = 60 * 60 * 1000;
const DAY = 24 * HOUR;
const WEEK = 7 * DAY;
const MONTH = 30.4375 * DAY;
const YEAR = 365.2425 * DAY;

const NATURAL_INTERVALS: Array<NaturalTimeInterval & {approximateMilliseconds: number}> = [
  // Equivalent calendar boundaries use one canonical representation: 24 hours
  // is a day, 7 days is a week, and 12 months is a year.
  ...[1, 2, 3, 6, 12].map((interval) => ({unit: 'hour' as const, interval, approximateMilliseconds: interval * HOUR})),
  ...[1, 2, 3].map((interval) => ({unit: 'day' as const, interval, approximateMilliseconds: interval * DAY})),
  {unit: 'week' as const, interval: 1, approximateMilliseconds: WEEK},
  ...[2, 4].map((interval) => ({unit: 'week' as const, interval, approximateMilliseconds: interval * WEEK})),
  ...[1, 2, 3, 6].map((interval) => ({unit: 'month' as const, interval, approximateMilliseconds: interval * MONTH})),
  ...[1, 2, 5, 10].map((interval) => ({unit: 'year' as const, interval, approximateMilliseconds: interval * YEAR})),
];

const clampTarget = (targetLabelCount: number): number => Math.max(2, Math.round(targetLabelCount));

const estimatedTickCount = (span: number, approximateInterval: number): number => (
  Math.floor(span / approximateInterval) + 1
);

const canonicalizeNaturalInterval = (interval: NaturalTimeInterval): NaturalTimeInterval => {
  if (interval.unit === 'hour' && interval.interval === 24) return {unit: 'day', interval: 1};
  if (interval.unit === 'day' && interval.interval === 7) return {unit: 'week', interval: 1};
  if (interval.unit === 'month' && interval.interval === 12) return {unit: 'year', interval: 1};
  return interval;
};

export const getNaturalIntervalDuration = (interval: NaturalTimeInterval): number => {
  const canonical = canonicalizeNaturalInterval(interval);
  const candidate = NATURAL_INTERVALS.find((entry) => (
    entry.unit === canonical.unit && entry.interval === canonical.interval
  ));
  if (candidate == null) throw new Error(`Unsupported natural time interval: ${interval.interval} ${interval.unit}`);
  return candidate.approximateMilliseconds;
};

const chooseNaturalIntervalForSpan = (
  planningSpan: number,
  targetLabelCount: number,
): NaturalTimeInterval => {
  const span = Math.max(0, planningSpan);
  const target = clampTarget(targetLabelCount);
  const idealSpacing = span / target;
  let index = NATURAL_INTERVALS.findIndex((candidate) => candidate.approximateMilliseconds >= idealSpacing);
  if (index < 0) index = NATURAL_INTERVALS.length - 1;

  // A start tick is always retained, so prefer one step larger when the first
  // suitable interval would still visibly exceed the requested label budget.
  while (
    index < NATURAL_INTERVALS.length - 1 &&
    estimatedTickCount(span, NATURAL_INTERVALS[index]!.approximateMilliseconds) > target + 1
  ) {
    index += 1;
  }
  const selected = NATURAL_INTERVALS[index]!;
  return {unit: selected.unit, interval: selected.interval};
};

/** Selects a human calendar interval rather than a frame-specific arbitrary duration. */
export const chooseNaturalInterval = (
  domain: TimeDomain,
  targetLabelCount: number,
): NaturalTimeInterval => chooseNaturalIntervalForSpan(domain.end - domain.start, targetLabelCount);

const daysInUtcMonth = (year: number, monthIndex: number): number => (
  new Date(Date.UTC(year, monthIndex + 1, 0)).getUTCDate()
);

/** Adds calendar months while retaining the original day where it exists. */
export const addUtcMonthsSafely = (date: Date, months: number): Date => {
  const targetMonth = date.getUTCMonth() + months;
  const targetYear = date.getUTCFullYear() + Math.floor(targetMonth / 12);
  const normalizedMonth = ((targetMonth % 12) + 12) % 12;
  return new Date(Date.UTC(
    targetYear,
    normalizedMonth,
    Math.min(date.getUTCDate(), daysInUtcMonth(targetYear, normalizedMonth)),
    date.getUTCHours(),
    date.getUTCMinutes(),
    date.getUTCSeconds(),
    date.getUTCMilliseconds(),
  ));
};

const formatterFor = (domain: TimeDomain, unit: TickTimeUnit): TimeTickFormatter => {
  const startYear = new Date(domain.start).getUTCFullYear();
  const endYear = new Date(domain.end).getUTCFullYear();
  if (unit === 'year') return 'year';
  if (unit === 'month') return 'month-year';
  if (unit === 'hour') return domain.end - domain.start <= DAY ? 'hour' : 'hour-date';
  return startYear === endYear ? 'short-date' : 'long-date';
};

/** Formats a tick according to the immutable plan, always in UTC. */
export const formatTimeTick = (timestamp: number, formatter: TimeTickFormatter): string => {
  const date = new Date(timestamp);
  const hour = date.getUTCHours() % 12 || 12;
  const meridiem = date.getUTCHours() < 12 ? 'AM' : 'PM';
  const clock = `${hour}:${pad(date.getUTCMinutes())} ${meridiem}`;
  const compactClock = date.getUTCMinutes() === 0 ? `${hour} ${meridiem}` : clock;
  if (formatter === 'hour') return clock;
  if (formatter === 'hour-date') return `${monthName(date)} ${date.getUTCDate()}, ${compactClock}`;
  if (formatter === 'short-date') return `${monthName(date)} ${date.getUTCDate()}`;
  if (formatter === 'long-date') return `${monthName(date)} ${date.getUTCDate()}, ${date.getUTCFullYear()}`;
  if (formatter === 'month-year') return `${monthName(date)} ${date.getUTCFullYear()}`;
  return String(date.getUTCFullYear());
};

const tickKey = (timestamp: number, unit: TickTimeUnit, interval: number): string => (
  `${unit}:${interval}:${new Date(timestamp).toISOString()}`
);

const firstYearBoundaryAfter = (date: Date): Date => {
  const boundary = new Date(Date.UTC(date.getUTCFullYear(), 0, 1));
  if (boundary.getTime() <= date.getTime()) boundary.setUTCFullYear(boundary.getUTCFullYear() + 1);
  return boundary;
};

/** Generates calendar-aware complete ticks, including the exact dataset start. */
export const generateCalendarTicks = (
  domain: TimeDomain,
  interval: NaturalTimeInterval,
  formatter: TimeTickFormatter,
): TemporalTick[] => {
  if (!Number.isFinite(domain.start) || !Number.isFinite(domain.end) || domain.end < domain.start) return [];
  const start = new Date(domain.start);
  const ticks: TemporalTick[] = [{
    key: tickKey(domain.start, interval.unit, interval.interval),
    label: formatTimeTick(domain.start, formatter),
    timestamp: domain.start,
  }];
  const push = (date: Date): boolean => {
    if (date.getTime() > domain.end) return false;
    if (date.getTime() > domain.start) {
      ticks.push({
        key: tickKey(date.getTime(), interval.unit, interval.interval),
        label: formatTimeTick(date.getTime(), formatter),
        timestamp: date.getTime(),
      });
    }
    return true;
  };

  if (interval.unit === 'year') {
    let cursor = firstYearBoundaryAfter(start);
    while (push(cursor)) cursor = new Date(Date.UTC(cursor.getUTCFullYear() + interval.interval, 0, 1));
    return ticks;
  }

  for (let step = 1; ; step += 1) {
    const cursor = interval.unit === 'hour'
      ? new Date(domain.start + step * interval.interval * HOUR)
      : interval.unit === 'day'
        ? new Date(domain.start + step * interval.interval * DAY)
        : interval.unit === 'week'
          ? new Date(domain.start + step * interval.interval * WEEK)
          : addUtcMonthsSafely(start, step * interval.interval);
    if (!push(cursor)) break;
  }
  return ticks;
};

const createPlan = (
  domain: TimeDomain,
  targetLabelCount: number,
  planningSpan: number,
  forcedInterval?: NaturalTimeInterval,
): TimeTickPlan => {
  const target = clampTarget(targetLabelCount);
  const naturalInterval = forcedInterval ?? chooseNaturalIntervalForSpan(planningSpan, target);
  const formatter = formatterFor(domain, naturalInterval.unit);
  return {
    formatter,
    interval: naturalInterval.interval,
    maximumVisibleLabels: target,
    planningSpan: Math.max(0, planningSpan),
    targetLabelCount: target,
    ticks: generateCalendarTicks(domain, naturalInterval, formatter),
    unit: naturalInterval.unit,
  };
};

/** Creates one stable plan for a full-domain chart or a revealing phase. */
export const createTimeTickPlan = (
  domain: TimeDomain,
  targetLabelCount: number,
): TimeTickPlan => createPlan(domain, targetLabelCount, domain.end - domain.start);

const getFinerNaturalInterval = (interval: NaturalTimeInterval): NaturalTimeInterval | null => {
  const canonical = canonicalizeNaturalInterval(interval);
  const index = NATURAL_INTERVALS.findIndex((entry) => (
    entry.unit === canonical.unit && entry.interval === canonical.interval
  ));
  if (index <= 0) return null;
  const finer = NATURAL_INTERVALS[index - 1]!;
  return {unit: finer.unit, interval: finer.interval};
};

/** The revealing chart deliberately changes density exactly once at 30%. */
export const createRevealingTickPlans = (domain: TimeDomain): RevealingTickPlans => {
  const switchProgress = 0.3;
  const fullSpan = Math.max(0, domain.end - domain.start);
  const initialPlanningSpan = fullSpan * switchProgress;
  const optimalPlan = createPlan(domain, 6, fullSpan);
  let initialPlan = createPlan(domain, 9, initialPlanningSpan);

  // A revealing chart must begin at a genuinely denser calendar scale. Very
  // short histories are the only valid case where there is no finer interval.
  if (
    getNaturalIntervalDuration(initialPlan) >= getNaturalIntervalDuration(optimalPlan)
  ) {
    const finer = getFinerNaturalInterval(initialPlan);
    if (finer != null) initialPlan = createPlan(domain, 9, initialPlanningSpan, finer);
  }

  return {initialPlan, optimalPlan, switchProgress};
};

export const getRevealingTickPlan = (
  plans: RevealingTickPlans,
  progress: number,
): TimeTickPlan => progress < plans.switchProgress ? plans.initialPlan : plans.optimalPlan;

const estimatedLabelWidth = (label: string, fontSize: number): number => (
  Math.max(fontSize * 2.4, label.length * fontSize * 0.58 + fontSize)
);

/** Filters an immutable plan without introducing future or overlapping labels. */
export const filterRevealedTicks = (
  plan: TimeTickPlan,
  visibleDomain: TimeDomain,
  currentTimestamp: number,
  plotWidth: number,
  fontSize: number,
  projectTimestamp = (timestamp: number) => timestamp,
  advances?: Readonly<Record<string, number>>,
): TemporalTick[] => {
  const eligible = plan.ticks.filter((tick) => (
    tick.timestamp === plan.ticks[0]?.timestamp || (
      projectTimestamp(tick.timestamp) >= visibleDomain.start &&
      projectTimestamp(tick.timestamp) <= visibleDomain.end &&
      tick.timestamp <= currentTimestamp
    )
  ));
  const selected: TemporalTick[] = [];
  let previousX = Number.NEGATIVE_INFINITY;
  let previousWidth = 0;
  for (const tick of eligible) {
    if (selected.length >= plan.maximumVisibleLabels) break;
    const span = visibleDomain.end - visibleDomain.start;
    const x = span <= 0 ? plotWidth / 2 : ((projectTimestamp(tick.timestamp) - visibleDomain.start) / span) * plotWidth;
    const width = advances == null ? estimatedLabelWidth(tick.label, fontSize)
      : [...tick.label].reduce((sum, char) => sum + (advances[char] ?? 0.6), 0) * fontSize * 1.03;
    const gap = advances == null ? fontSize * 0.7 : Math.max(6, fontSize * 0.3);
    if (selected.length > 0 && x - previousX < (previousWidth + width) / 2 + gap) continue;
    selected.push(tick);
    previousX = x;
    previousWidth = width;
  }
  return selected;
};

const startOf = (date: Date, granularity: TemporalGranularity): Date => {
  const result = new Date(date);
  result.setUTCSeconds(0, 0);
  if (granularity === 'hour') result.setUTCMinutes(0);
  else if (granularity === 'day') result.setUTCHours(0, 0, 0, 0);
  else if (granularity === 'week') {
    result.setUTCHours(0, 0, 0, 0);
    result.setUTCDate(result.getUTCDate() - ((result.getUTCDay() + 6) % 7));
  } else if (granularity === 'month') {
    result.setUTCHours(0, 0, 0, 0); result.setUTCDate(1);
  } else if (granularity === 'quarter') {
    result.setUTCHours(0, 0, 0, 0); result.setUTCDate(1);
    result.setUTCMonth(Math.floor(result.getUTCMonth() / 3) * 3);
  } else {
    result.setUTCHours(0, 0, 0, 0); result.setUTCDate(1); result.setUTCMonth(0);
  }
  return result;
};

const nextBoundary = (date: Date, granularity: TemporalGranularity): Date => {
  const result = startOf(date, granularity);
  if (granularity === 'hour') result.setUTCHours(result.getUTCHours() + 1);
  else if (granularity === 'day') result.setUTCDate(result.getUTCDate() + 1);
  else if (granularity === 'week') result.setUTCDate(result.getUTCDate() + 7);
  else if (granularity === 'month') result.setUTCMonth(result.getUTCMonth() + 1);
  else if (granularity === 'quarter') result.setUTCMonth(result.getUTCMonth() + 3);
  else result.setUTCFullYear(result.getUTCFullYear() + 1);
  return result;
};

const keyFor = (date: Date, granularity: TemporalGranularity): string => {
  const year = date.getUTCFullYear();
  const month = date.getUTCMonth() + 1;
  const day = date.getUTCDate();
  if (granularity === 'hour') return `hour:${year}-${pad(month)}-${pad(day)}T${pad(date.getUTCHours())}`;
  if (granularity === 'day') return `day:${year}-${pad(month)}-${pad(day)}`;
  if (granularity === 'week') {
    const weekStart = startOf(date, 'week');
    return `week:${weekStart.getUTCFullYear()}-${pad(weekStart.getUTCMonth() + 1)}-${pad(weekStart.getUTCDate())}`;
  }
  if (granularity === 'month') return `month:${year}-${pad(month)}`;
  if (granularity === 'quarter') return `quarter:${year}-Q${Math.floor(date.getUTCMonth() / 3) + 1}`;
  return `year:${year}`;
};

const labelFor = (date: Date, granularity: TemporalGranularity): string => {
  if (granularity === 'hour') return `${pad(date.getUTCHours())}:00`;
  if (granularity === 'day' || granularity === 'week') return `${date.getUTCDate()} ${monthName(date)}`;
  if (granularity === 'month') return `${monthName(date)} ${date.getUTCFullYear()}`;
  if (granularity === 'quarter') return `Q${Math.floor(date.getUTCMonth() / 3) + 1} ${date.getUTCFullYear()}`;
  return String(date.getUTCFullYear());
};

export const getTemporalGranularity = (domain: TimeDomain): TemporalGranularity => {
  const span = Math.max(0, domain.end - domain.start);
  const day = 24 * 60 * 60 * 1000;
  if (span <= 2 * day) return 'hour';
  if (span <= 45 * day) return 'day';
  if (span <= 18 * 31 * day) return 'month';
  if (span <= 5 * 366 * day) return 'quarter';
  return 'year';
};

/** Formats the animated current time one semantic level finer than axis labels. */
export const formatCurrentTemporalTime = (
  timestamp: number,
  axisGranularity: TemporalGranularity,
): string => {
  const date = new Date(timestamp);
  if (axisGranularity === 'year' || axisGranularity === 'quarter') {
    return `${monthName(date)} ${date.getUTCFullYear()}`;
  }
  if (axisGranularity === 'month' || axisGranularity === 'week') {
    return `${date.getUTCDate()} ${monthName(date)}`;
  }
  return `${date.getUTCDate()} ${monthName(date)}, ${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}`;
};

/** Builds immutable semantic timestamps once from the complete data range. */
export const createCanonicalTickRegistry = (
  dataDomain: TimeDomain,
  granularity: TemporalGranularity,
): TemporalTick[] => {
  if (dataDomain.end < dataDomain.start) return [];
  const first = new Date(dataDomain.start);
  const ticks: TemporalTick[] = [{
    key: keyFor(first, granularity),
    label: labelFor(first, granularity),
    timestamp: dataDomain.start,
  }];
  let cursor = nextBoundary(first, granularity);
  while (cursor.getTime() <= dataDomain.end) {
    ticks.push({key: keyFor(cursor, granularity), label: labelFor(cursor, granularity), timestamp: cursor.getTime()});
    cursor = nextBoundary(cursor, granularity);
  }
  return ticks;
};

/** Filters the immutable registry; it never recalculates a tick timestamp. */
export const filterCanonicalTicks = (
  registry: readonly TemporalTick[],
  visibleDomain: TimeDomain,
  currentTime: number,
): TemporalTick[] => registry.filter((tick) => (
  tick.timestamp >= visibleDomain.start &&
  tick.timestamp <= visibleDomain.end &&
  tick.timestamp <= currentTime
));

/** Compatibility helper for tests and non-animated call sites. */
export const generateTemporalTicks = ({
  currentTime,
  granularity,
  visibleDomainEnd,
  visibleDomainStart,
}: {
  currentTime: number;
  granularity: TemporalGranularity;
  timezone?: 'UTC';
  visibleDomainEnd: number;
  visibleDomainStart: number;
}): TemporalTick[] => filterCanonicalTicks(
  createCanonicalTickRegistry({start: visibleDomainStart, end: visibleDomainEnd}, granularity),
  {start: visibleDomainStart, end: visibleDomainEnd},
  currentTime,
);

export const getAdaptiveTimeTicks = (
  fullDomain: TimeDomain,
  visibleDomain: TimeDomain = fullDomain,
): TemporalTick[] => filterCanonicalTicks(
  createCanonicalTickRegistry(fullDomain, getTemporalGranularity(fullDomain)),
  visibleDomain,
  visibleDomain.end,
);

export const getTimelineTimestamp = (timestamps: readonly string[], position: number): string | null => {
  if (timestamps.length === 0) return null;
  const lower = clamp(Math.floor(position), 0, timestamps.length - 1);
  const upper = Math.min(lower + 1, timestamps.length - 1);
  const local = clamp(position - lower, 0, 1);
  const lowerTime = Date.parse(timestamps[lower]!);
  const upperTime = Date.parse(timestamps[upper]!);
  return new Date(lowerTime + (upperTime - lowerTime) * local).toISOString();
};
