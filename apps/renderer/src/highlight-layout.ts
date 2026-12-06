export type HighlightZone = {
  id: string;
  x: number;
  width: number;
};

export type HighlightZoneEnvelope = HighlightZone & {
  expanded: boolean;
  strength: number;
};

const HIGHLIGHT_ENVELOPE_MAX_WIDTH = 14;
const HIGHLIGHT_ENVELOPE_RANGE_FRACTION = 0.02;

export type HighlightLabelLayout = HighlightZone & {
  lines: string[];
  maximumCharacters: number;
  x: number;
  y: number;
};

export type HighlightTextWrap = {
  availableWidth: number;
  measuredWidth?: number;
  lines: string[];
  maximumCharacters: number;
};

const clamp = (value: number, minimum: number, maximum: number): number => Math.min(Math.max(value, minimum), maximum);

/** Add a clipped presentation envelope without changing the verified zone. */
export const resolveHighlightZoneEnvelope = (
  zone: HighlightZone,
  bounds: {left: number; right: number},
  fullRangeWidth?: number,
): HighlightZoneEnvelope => {
  const availableWidth = Math.max(0, bounds.right - bounds.left);
  const targetWidth = Math.min(
    HIGHLIGHT_ENVELOPE_MAX_WIDTH,
    Math.max(0, fullRangeWidth ?? availableWidth) * HIGHLIGHT_ENVELOPE_RANGE_FRACTION,
    availableWidth,
  );
  if (zone.width >= targetWidth || targetWidth === 0) return {...zone, expanded: false, strength: 0};
  const center = zone.x + zone.width / 2;
  const progress = clamp((targetWidth - zone.width) / (targetWidth / 2), 0, 1);
  return {
    ...zone,
    expanded: true,
    strength: progress * progress * (3 - 2 * progress),
    width: targetWidth,
    x: clamp(center - targetWidth / 2, bounds.left, bounds.right - targetWidth),
  };
};

/** Preserve manual line breaks, then wrap each line for its stable text lane. */
export const wrapHighlightText = (text: string, maximumCharacters: number, measure = (value: string): number => value.length): string[] => {
  const lines: string[] = [];
  for (const paragraph of text.replace(/\\n/g, '\n').split('\n')) {
    const words = paragraph.split(/\s+/).filter(Boolean);
    let line = '';
    for (const word of words) {
      const candidate = line === '' ? word : `${line} ${word}`;
      if (line !== '' && measure(candidate) > maximumCharacters) {
        lines.push(line);
        line = word;
      } else {
        line = candidate;
      }
    }
    if (line !== '') lines.push(line);
  }
  return lines.length === 0 ? [''] : lines;
};

/** Resolve line breaks from fixed geometry before animated layout begins. */
export const resolveHighlightTextWrap = (
  text: string,
  availableWidth: number,
  fontSize = 22,
  advances?: Readonly<Record<string, number>>,
): HighlightTextWrap => {
  const stableWidth = Math.max(1, availableWidth);
  const maximumCharacters = Math.max(10, Math.floor(stableWidth / (fontSize * 0.55)));
  const measure = (value: string): number => [...value].reduce((sum, char) => sum + (advances?.[char] ?? 0.6), 0) * fontSize * 1.03;
  const lines = advances == null ? wrapHighlightText(text, maximumCharacters) : wrapHighlightText(text, stableWidth, measure);
  return {
    availableWidth: stableWidth,
    measuredWidth: advances == null ? undefined : Math.min(stableWidth, Math.max(...lines.map(measure))),
    lines,
    maximumCharacters,
  };
};

/**
 * Keep every label tied to its zone. Labels are ordered by source chronology
 * upstream, and consecutive collisions occupy deterministic vertical lanes.
 */
export const layoutHighlightLabels = (
  zones: readonly HighlightZone[],
  texts: Readonly<Record<string, string | null | undefined>>,
  bounds: {left: number; right: number; top: number; bottom: number},
  fontSize = 22,
  stableWraps: Readonly<Record<string, HighlightTextWrap | undefined>> = {},
): HighlightLabelLayout[] => {
  const layouts: HighlightLabelLayout[] = [];
  let previous: HighlightLabelLayout | null = null;
  for (const zone of zones) {
    const text = texts[zone.id];
    if (text == null || text.trim() === '') continue;
    const stableWrap = stableWraps[zone.id];
    const availableWidth = stableWrap?.availableWidth
      ?? Math.max(220, Math.min((bounds.right - bounds.left) * 0.55, bounds.right - bounds.left));
    const {lines, maximumCharacters} = stableWrap
      ?? resolveHighlightTextWrap(text, availableWidth, fontSize);
    const textWidth = stableWrap?.measuredWidth ?? availableWidth;
    const x = clamp(zone.x + zone.width / 2, bounds.left + textWidth / 2, bounds.right - textWidth / 2);
    const labelHeight = lines.length * fontSize * 1.22;
    const previousLayout = previous;
    const collides: boolean = previousLayout != null
      && Math.abs(previousLayout.x - x) < (previousLayout.width + textWidth) / 2 + 8;
    const preferredY = Math.max(
      bounds.top + labelHeight / 2,
      bounds.bottom - labelHeight / 2,
    );
    const y: number = collides && previousLayout != null
      ? Math.max(bounds.top + labelHeight / 2, previousLayout.y - previousLayout.lines.length * fontSize * 1.22 / 2 - labelHeight / 2 - 8)
      : preferredY;
    const layout: HighlightLabelLayout = {...zone, width: textWidth, lines, maximumCharacters, x, y};
    layouts.push(layout);
    previous = layout;
  }
  return layouts;
};
