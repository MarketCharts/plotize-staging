import assert from 'node:assert/strict';
import test from 'node:test';
import {positionEndpointLabels} from './endpoint-labels';

test('separates overlapping endpoint labels deterministically', () => {
  const labels = positionEndpointLabels([
    {source: 'b', label: 'Beta', anchorX: 600, anchorY: 200},
    {source: 'a', label: 'Alpha', anchorX: 600, anchorY: 202},
  ], 80, 500, 30);

  assert.equal(labels[1]!.labelY - labels[0]!.labelY >= 30, true);
  assert.deepEqual(labels.map((label) => label.source), ['b', 'a']);
  assert.equal(labels.some((label) => label.displaced), true);
});

test('keeps a single endpoint label exactly aligned with its endpoint', () => {
  const [label] = positionEndpointLabels([
    {source: 'alpha', label: 'Alpha', anchorX: 600, anchorY: 216},
  ], 80, 500, 30);

  assert.equal(label!.labelY, 216);
  assert.equal(label!.displaced, false);
});

test('does not move already-separated labels', () => {
  const labels = positionEndpointLabels([
    {source: 'alpha', label: 'Alpha', anchorX: 600, anchorY: 160},
    {source: 'beta', label: 'Beta', anchorX: 600, anchorY: 260},
  ], 80, 500, 30);

  assert.deepEqual(labels.map((label) => label.labelY), [160, 260]);
  assert.equal(labels.every((label) => !label.displaced), true);
});

test('packs complete one to four line boxes with a real edge gap', () => {
  const heights = [34, 67, 100, 133];
  const input = heights.map((height, index) => ({source: String(index), label: 'Label', height, anchorX: 600, anchorY: 200 + index}));
  const labels = positionEndpointLabels(input, 80, 600, 12);
  assert.equal(labels.length, 4);
  for (let index = 1; index < labels.length; index += 1) {
    assert.ok(labels[index]!.labelY - labels[index - 1]!.labelY >= (heights[index]! + heights[index - 1]!) / 2 + 12);
  }
  assert.ok(labels[0]!.labelY - heights[0]! / 2 >= 80);
  assert.ok(labels.at(-1)!.labelY + heights.at(-1)! / 2 <= 600);
  assert.deepEqual(labels, positionEndpointLabels(input, 80, 600, 12));
});

test('labels follow current endpoint order through crossovers, even with final-frame plans', () => {
  const input = ['July', 'June', 'August'].map((source, index) => ({
    source, label: source, height: index === 1 ? 90 : 30, anchorX: 600,
  }));
  for (const [anchors, expected] of [
    [[201, 200, 202], ['June', 'July', 'August']],
    [[200, 200, 202], ['July', 'June', 'August']],
    [[199, 200, 202], ['July', 'June', 'August']],
  ] as const) {
    const labels = positionEndpointLabels(input.map((item, index) => ({...item, anchorY: anchors[index]!})), 80, 500, 12);
    assert.deepEqual(labels.map((label) => label.source), expected);
    assert.deepEqual(labels, positionEndpointLabels([...labels].reverse(), 80, 500, 12));
    for (let index = 1; index < labels.length; index += 1) {
      const previous = labels[index - 1]!, current = labels[index]!;
      assert.ok(current.labelY - previous.labelY >= (current.height! + previous.height!) / 2 + 12);
    }
  }
});

test('impossible multiline layouts report an error instead of overlapping or dropping labels', () => {
  assert.throws(() => positionEndpointLabels([
    {source: 'alpha', label: 'Alpha', anchorX: 600, anchorY: 160, height: 200},
    {source: 'beta', label: 'Beta', anchorX: 600, anchorY: 260, height: 200},
  ], 80, 300, 12), /cannot fit/);
});
