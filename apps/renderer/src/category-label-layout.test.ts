import assert from 'node:assert/strict';
import test from 'node:test';
import {
  getPieLabelAnchor,
  getPieSliceMidAngle,
  layoutPieLabels,
  wrapPresentationLabel,
} from './category-label-layout';

const bounds = {bottom: 1274, left: 32, right: 1048, top: 472};

const assertOnMidpointRay = (
  label: ReturnType<typeof layoutPieLabels>[number],
  centerX: number,
  centerY: number,
) => {
  const boxCenterX = (label.box.left + label.box.right) / 2;
  const boxCenterY = (label.box.top + label.box.bottom) / 2;
  const anchorVector = [label.anchorX - centerX, label.anchorY - centerY] as const;
  const labelVector = [boxCenterX - centerX, boxCenterY - centerY] as const;
  const crossProduct = anchorVector[0] * labelVector[1] - anchorVector[1] * labelVector[0];
  const dotProduct = anchorVector[0] * labelVector[0] + anchorVector[1] * labelVector[1];
  assert.ok(Math.abs(crossProduct) < 1e-6, `${label.id} moved off its midpoint ray`);
  assert.ok(dotProduct > 0, `${label.id} moved behind its slice`);
};

test('wraps long category labels by words without losing content', () => {
  const lines = wrapPresentationLabel('Will a very long Polymarket-style market label remain fully readable', 14);

  assert.ok(lines.length > 2);
  assert.equal(lines.join('').replace(/\s/g, ''), 'WillaverylongPolymarket-stylemarketlabelremainfullyreadable');
});

test('keeps unbroken labels in readable fragments rather than character columns', () => {
  const lines = wrapPresentationLabel('VeryLongPolymarketMarketIdentifier', 1);

  assert.ok(lines.length > 1);
  assert.ok(lines.every((line) => line.length >= 8));
  assert.equal(lines.join(''), 'VeryLongPolymarketMarketIdentifier');
});

test('keeps every direct label on its current slice midpoint ray', () => {
  const centerX = 540;
  const centerY = 816;
  const labels = layoutPieLabels([
    {id: 'right', startAngle: -45, endAngle: 45, text: 'Right side category\n57.5%', fontSize: 24, maximumWidth: 200},
    {id: 'bottom', startAngle: 45, endAngle: 135, text: 'Bottom category\n31.2%', fontSize: 24, maximumWidth: 200},
    {id: 'left', startAngle: 135, endAngle: 225, text: 'Left side category\n11.3%', fontSize: 24, maximumWidth: 200},
  ], centerX, centerY, 285, bounds, 10);

  for (const label of labels) {
    assertOnMidpointRay(label, centerX, centerY);
    assert.ok(label.box.left >= bounds.left && label.box.right <= bounds.right);
    assert.ok(label.box.top >= bounds.top && label.box.bottom <= bounds.bottom);
    const closestX = Math.min(label.box.right, Math.max(label.box.left, centerX));
    const closestY = Math.min(label.box.bottom, Math.max(label.box.top, centerY));
    assert.ok(Math.hypot(closestX - centerX, closestY - centerY) >= 294.9);
  }
});

test('side labels remain attached instead of stopping in a vertical lane', () => {
  const centerX = 540;
  const centerY = 816;
  const labels = layoutPieLabels([
    {id: 'east', startAngle: -20, endAngle: 20, text: 'A long category label on the exact right side\n69.5%', fontSize: 24, maximumWidth: 200},
    {id: 'west', startAngle: 160, endAngle: 200, text: 'A long category label on the exact left side\n25.5%', fontSize: 24, maximumWidth: 200},
  ], centerX, centerY, 285, bounds, 10);

  for (const label of labels) {
    assert.equal(label.textY, centerY);
    assertOnMidpointRay(label, centerX, centerY);
    assert.ok(label.width <= label.maximumWidth);
    assert.ok(label.lines.length > 1);
  }
});

test('keeps resolved width and line breaks fixed while a slice moves', () => {
  const input = {id: 'moving', text: 'Will Anthropic IPO by September 30 2026 Yes\n12.5%', fontSize: 24, maximumWidth: 180};
  const side = layoutPieLabels([{...input, startAngle: -20, endAngle: 20}], 540, 816, 285, bounds, 10)[0]!;
  const top = layoutPieLabels([{...input, startAngle: 250, endAngle: 290}], 540, 816, 285, bounds, 10)[0]!;

  assert.equal(side.width, top.width);
  assert.deepEqual(side.lines, top.lines);
  assert.ok(Math.abs(Math.hypot(side.textX - 540, side.textY - 816)
    - Math.hypot(top.textX - 540, top.textY - 816)) < 1e-8);
  assertOnMidpointRay(side, 540, 816);
  assertOnMidpointRay(top, 540, 816);
});

test('short labels stay close and use one orbit even when numeric values change', () => {
  for (let angle = -90; angle < 270; angle += 5) {
    const [label] = layoutPieLabels([{
      id: 'walk', text: `Walk\n${20 + angle / 10}%`, startAngle: angle - 5, endAngle: angle + 5,
      fontSize: 24, maximumWidth: 200, measuredWidth: 52, measuredHeight: 57,
    }], 540, 816, 285, bounds, 6);
    const distance = Math.hypot(label!.textX - 540, label!.textY - 816);
    assert.ok(Math.abs(distance - (291 + Math.hypot(52, 57) / 2)) < 1e-8);
    const closestX = Math.min(label!.box.right, Math.max(label!.box.left, 540));
    const closestY = Math.min(label!.box.bottom, Math.max(label!.box.top, 816));
    assert.ok(Math.hypot(closestX - 540, closestY - 816) >= 291 - 1e-8);
  }
});

test('anchors every label to changing current slice angles using stable IDs', () => {
  const input = {fontSize: 24, maximumWidth: 220, text: 'Readable market label'};
  const first = layoutPieLabels([
    {...input, id: 'stable-alpha', startAngle: -90, endAngle: 30},
    {...input, id: 'renamed-beta', startAngle: 30, endAngle: 270},
  ], 480, 320, 180, {bottom: 610, left: 32, right: 928, top: 20}, 14);
  const second = layoutPieLabels([
    {...input, id: 'stable-alpha', startAngle: -90, endAngle: 150},
    {...input, id: 'renamed-beta', startAngle: 150, endAngle: 270},
  ], 480, 320, 180, {bottom: 610, left: 32, right: 928, top: 20}, 14);
  const reordered = layoutPieLabels([
    {...input, id: 'renamed-beta', startAngle: 150, endAngle: 270},
    {...input, id: 'stable-alpha', startAngle: -90, endAngle: 150},
  ], 480, 320, 180, {bottom: 610, left: 32, right: 928, top: 20}, 14);
  const firstAlpha = first.find((label) => label.id === 'stable-alpha')!;
  const secondAlpha = second.find((label) => label.id === 'stable-alpha')!;
  const expected = getPieLabelAnchor(480, 320, 180, -90, 150);

  assert.equal(getPieSliceMidAngle(-90, 150), 30);
  assert.equal(secondAlpha.midAngle, 30);
  assert.equal(secondAlpha.anchorX, expected.x);
  assert.equal(secondAlpha.anchorY, expected.y);
  assert.notDeepEqual([firstAlpha.anchorX, firstAlpha.anchorY], [secondAlpha.anchorX, secondAlpha.anchorY]);
  assert.deepEqual(
    [reordered.find((label) => label.id === 'stable-alpha')!.anchorX, reordered.find((label) => label.id === 'stable-alpha')!.anchorY],
    [secondAlpha.anchorX, secondAlpha.anchorY],
  );
  assertOnMidpointRay(secondAlpha, 480, 320);
});
