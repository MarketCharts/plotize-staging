export type PieLabelInput = {
  endAngle: number;
  fontSize: number;
  id: string;
  maximumWidth: number;
  startAngle: number;
  text: string;
  measuredWidth?: number;
  measuredHeight?: number;
};

export type PieLabelLayout = PieLabelInput & {
  anchorX: number;
  anchorY: number;
  box: {bottom: number; left: number; right: number; top: number};
  height: number;
  lines: string[];
  midAngle: number;
  side: 'left' | 'right';
  textX: number;
  textY: number;
  width: number;
};

type Bounds = {bottom: number; left: number; right: number; top: number};

const radians = (angle: number): number => angle * Math.PI / 180;

export const getPieSliceMidAngle = (startAngle: number, endAngle: number): number => (
  (startAngle + endAngle) / 2
);

export const getPieLabelAnchor = (
  centerX: number,
  centerY: number,
  radius: number,
  startAngle: number,
  endAngle: number,
): {midAngle: number; x: number; y: number} => {
  const midAngle = getPieSliceMidAngle(startAngle, endAngle);
  return {
    midAngle,
    x: centerX + Math.cos(radians(midAngle)) * radius,
    y: centerY + Math.sin(radians(midAngle)) * radius,
  };
};

/** Split presentation text on words, preserving manual newlines and long words. */
export const wrapPresentationLabel = (text: string, maximumCharacters: number): string[] => {
  const limit = Math.max(8, Math.floor(maximumCharacters));
  const lines: string[] = [];
  for (const paragraph of text.replace(/\\n/g, '\n').split('\n')) {
    let current = '';
    for (const word of paragraph.trim().split(/\s+/).filter(Boolean)) {
      const chunks = word.length > limit
        ? Array.from({length: Math.ceil(word.length / limit)}, (_, index) => word.slice(index * limit, (index + 1) * limit))
        : [word];
      if (chunks.length > 1 && chunks.at(-1)!.length < limit / 2) {
        const lastChunk = chunks.pop()!;
        chunks[chunks.length - 1] = `${chunks[chunks.length - 1]}${lastChunk}`;
      }
      for (const chunk of chunks) {
        const candidate = current === '' ? chunk : `${current} ${chunk}`;
        if (current !== '' && candidate.length > limit) {
          lines.push(current);
          current = chunk;
        } else {
          current = candidate;
        }
      }
    }
    if (current !== '') lines.push(current);
  }
  return lines.length > 0 ? lines : [''];
};

/**
 * Place every fixed-width label box on its current slice's midpoint ray.
 * Width and wrapping are resolved once, before animation, so labels only move.
 */
export const layoutPieLabels = (
  labels: readonly PieLabelInput[],
  centerX: number,
  centerY: number,
  radius: number,
  _bounds: Bounds,
  gap = 14,
): PieLabelLayout[] => labels.map((label) => {
  const anchor = getPieLabelAnchor(centerX, centerY, radius, label.startAngle, label.endAngle);
  const cosine = Math.cos(radians(anchor.midAngle));
  const sine = Math.sin(radians(anchor.midAngle));
  const side = cosine < 0 ? 'left' as const : 'right' as const;
  const lines = wrapPresentationLabel(
    label.text,
    Math.max(8, Math.floor(label.maximumWidth / Math.max(1, label.fontSize * 0.56))),
  );
  const width = label.measuredWidth ?? Math.max(...lines.map(line => line.length)) * label.fontSize * 0.56;
  const height = label.measuredHeight ?? lines.length * label.fontSize * 1.18;
  // The half-diagonal clears the ring without changing the orbit at each angle.
  const clearance = gap + Math.hypot(width, height) / 2;
  const boxCenterX = anchor.x + cosine * clearance;
  const boxCenterY = anchor.y + sine * clearance;
  return {
    ...label,
    anchorX: anchor.x,
    anchorY: anchor.y,
    box: {
      bottom: boxCenterY + height / 2,
      left: boxCenterX - width / 2,
      right: boxCenterX + width / 2,
      top: boxCenterY - height / 2,
    },
    height,
    lines,
    midAngle: anchor.midAngle,
    side,
    textX: boxCenterX,
    textY: boxCenterY,
    width,
  };
});
