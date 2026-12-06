import assert from 'node:assert/strict';
import test from 'node:test';
import {layoutHighlightLabels, resolveHighlightTextWrap, resolveHighlightZoneEnvelope, wrapHighlightText} from './highlight-layout';

test('adds a centered minimum-width envelope around a short verified zone', () => {
  const envelope = resolveHighlightZoneEnvelope(
    {id: 'short', x: 300, width: 3},
    {left: 100, right: 800},
  );

  assert.equal(envelope.expanded, true);
  assert.equal(envelope.width, 14);
  assert.equal(envelope.x + envelope.width / 2, 301.5);
});

test('clips a short envelope at plot edges and leaves wide zones unchanged', () => {
  const clipped = resolveHighlightZoneEnvelope(
    {id: 'edge', x: 101, width: 2},
    {left: 100, right: 800},
  );
  const wide = resolveHighlightZoneEnvelope(
    {id: 'wide', x: 300, width: 80},
    {left: 100, right: 800},
  );

  assert.equal(clipped.x, 100);
  assert.equal(clipped.width, 14);
  assert.deepEqual(wide, {id: 'wide', x: 300, width: 80, expanded: false, strength: 0});
});

test('consecutive frames crossing the envelope threshold do not flash a stroke', () => {
  const opacity = (width: number) => resolveHighlightZoneEnvelope(
    {id: 'edge', x: 101, width}, {left: 100, right: 800},
  ).strength * 0.78;
  assert.ok(opacity(10) > opacity(12));
  assert.ok(opacity(13.5) < 0.02);
  assert.ok(opacity(13.9) < 0.001);
  assert.equal(opacity(14), 0);
  assert.equal(opacity(14.1), 0);
});

test('uses the final displayed data range for the point envelope on a revealing chart', () => {
  const envelope = resolveHighlightZoneEnvelope(
    {id: 'point', x: 240, width: 0},
    {left: 100, right: 600},
    375,
  );
  assert.equal(envelope.width, 7.5);
  assert.equal(envelope.x + envelope.width / 2, 240);
  assert.equal(envelope.strength, 1);
});

test('keeps highlight wording in a safe stable lane when its zone is near an edge', () => {
  const [layout] = layoutHighlightLabels(
    [{id: 'left-zone', x: 120, width: 180}],
    {'left-zone': 'A verified movement'},
    {left: 80, right: 900, top: 20, bottom: 140},
  );

  assert.equal(layout?.x, 305.5);
});

test('keeps all selected highlight labels and moves colliding labels into lanes', () => {
  const layouts = layoutHighlightLabels(
    [
      {id: 'first', x: 200, width: 180},
      {id: 'second', x: 225, width: 180},
      {id: 'third', x: 250, width: 180},
    ],
    {first: 'First', second: 'Second', third: 'Third'},
    {left: 80, right: 900, top: 20, bottom: 180},
  );

  assert.deepEqual(layouts.map((layout) => layout.id), ['first', 'second', 'third']);
  assert.ok(layouts[0]!.y > layouts[1]!.y);
  assert.ok(layouts[1]!.y > layouts[2]!.y);
});

test('wraps long highlight text while preserving manual line breaks', () => {
  assert.deepEqual(
    wrapHighlightText('First line\\nA long second line of verified wording', 12),
    ['First line', 'A long', 'second line', 'of verified', 'wording'],
  );
});

test('keeps precomputed highlight line breaks while animated zone width changes', () => {
  const text = 'Anthropic IPO odds slide sharply down';
  const stableWrap = resolveHighlightTextWrap(text, 190, 22);
  const narrow = layoutHighlightLabels(
    [{id: 'movement', x: 120, width: 80}],
    {movement: text},
    {left: 80, right: 900, top: 20, bottom: 160},
    22,
    {movement: stableWrap},
  )[0]!;
  const wide = layoutHighlightLabels(
    [{id: 'movement', x: 120, width: 280}],
    {movement: text},
    {left: 80, right: 900, top: 20, bottom: 160},
    22,
    {movement: stableWrap},
  )[0]!;

  assert.deepEqual(narrow.lines, wide.lines);
  assert.deepEqual(narrow.lines, stableWrap.lines);
});

test('uses a stable wide text lane above the chart instead of the narrow highlight zone', () => {
  const [layout] = layoutHighlightLabels(
    [{id: 'short-zone', x: 330, width: 8}],
    {'short-zone': 'A longer verified highlight title that should not become a stack of short lines'},
    {left: 80, right: 900, top: 28, bottom: 220},
    22,
  );

  assert.ok(layout!.maximumCharacters >= 20);
  assert.ok(layout!.y < 220);
  assert.equal(layout!.x, 334);
});

test('stable highlight wrapping preserves explicit newline sequences', () => {
  const wrap = resolveHighlightTextWrap('Anthropic IPO odds\\nslide sharply down', 240, 22);

  assert.equal(wrap.lines[0], 'Anthropic IPO odds');
  assert.equal(wrap.lines.slice(1).join(' '), 'slide sharply down');
});

test('measured text width preserves its true zone center and avoids unnecessary lanes', () => {
  const advances = {o: 0.5, n: 0.5, e: 0.5, t: 0.5, w: 0.5, ' ': 0.25};
  const wrap = resolveHighlightTextWrap('one two', 200, 20, advances);
  assert.deepEqual(wrap.lines, ['one two']);
  assert.ok(wrap.measuredWidth! < 70);
  const labels = layoutHighlightLabels(
    [{id: 'one', x: 70, width: 10}, {id: 'two', x: 170, width: 10}],
    {one: 'one two', two: 'one two'},
    {left: 0, right: 1000, top: 0, bottom: 220}, 20,
    {one: wrap, two: wrap},
  );
  assert.equal(labels[0]!.x, 75);
  assert.equal(labels[0]!.y, labels[1]!.y);
});

test('highlight labels sit at the bottom of their lane with collisions stacking upward', () => {
  const layouts = layoutHighlightLabels(
    [{id: 'one', x: 300, width: 60}, {id: 'two', x: 320, width: 60}],
    {one: 'First title', two: 'Second title'},
    {left: 0, right: 1000, top: 0, bottom: 220}, 24,
  );
  assert.equal(layouts[0]!.y + layouts[0]!.lines.length * 24 * 1.22 / 2, 220);
  assert.ok(layouts[1]!.y < layouts[0]!.y);
});
