export type EndpointLabel = {
  anchorX: number;
  anchorY: number;
  label: string;
  lines?: string[];
  height?: number;
  labelX?: number;
  source: string;
};

export type PositionedEndpointLabel = EndpointLabel & {
  labelY: number;
  displaced: boolean;
};

/**
 * Resolves only real endpoint collisions, preserving their vertical order and
 * minimizing movement away from each endpoint whenever there is room.
 */
export const positionEndpointLabels = (
  labels: readonly EndpointLabel[],
  minimumY: number,
  maximumY: number,
  minimumGap = 30,
): PositionedEndpointLabel[] => {
  const ordered = [...labels].sort((left, right) =>
    left.anchorY - right.anchorY || left.source.localeCompare(right.source));
  if (ordered.length === 0) return [];
  const heights = ordered.map((item) => item.height ?? 0);
  const gap = minimumGap;
  if (heights.reduce((sum, size) => sum + size, 0) + gap * (ordered.length - 1) > maximumY - minimumY) {
    throw new Error('Line labels cannot fit at the selected size; shorten labels or use a taller canvas');
  }
  const positions = ordered.map((item, index) => Math.min(maximumY - heights[index]! / 2, Math.max(minimumY + heights[index]! / 2, item.anchorY)));
  for (let index = 1; index < positions.length; index += 1) {
    positions[index] = Math.max(positions[index]!, positions[index - 1]! + (heights[index - 1]! + heights[index]!) / 2 + gap);
  }
  const overflow = positions.at(-1)! + heights.at(-1)! / 2 - maximumY;
  if (overflow > 0) {
    for (let index = 0; index < positions.length; index += 1) {
      positions[index] = positions[index]! - overflow;
    }
  }
  for (let index = positions.length - 2; index >= 0; index -= 1) {
    positions[index] = Math.min(positions[index]!, positions[index + 1]! - (heights[index]! + heights[index + 1]!) / 2 - gap);
  }
  const underflow = minimumY - (positions[0]! - heights[0]! / 2);
  if (underflow > 0) {
    for (let index = 0; index < positions.length; index += 1) {
      positions[index] = positions[index]! + underflow;
    }
  }
  return ordered.map((item, index) => ({
    ...item,
    labelY: positions[index]!,
    displaced: Math.abs(positions[index]! - item.anchorY) > 0.01,
  }));
};
