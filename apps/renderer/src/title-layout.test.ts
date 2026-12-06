import assert from 'node:assert/strict';
import test from 'node:test';
import {wrapChartTitle} from './title-layout';

test('wraps long chart titles into centered renderer lines without losing words', () => {
  const lines = wrapChartTitle('Anthropic and OpenAI model share changes through the summer', 22);
  assert.deepEqual(lines, ['Anthropic and OpenAI', 'model share changes', 'through the summer']);
  assert.equal(lines.join(' '), 'Anthropic and OpenAI model share changes through the summer');
});

test('preserves manual line breaks before applying automatic wrapping', () => {
  assert.deepEqual(wrapChartTitle('First line\nSecond line', 28), ['First line', 'Second line']);
  assert.deepEqual(wrapChartTitle('First\\nSecond', 28), ['First', 'Second']);
});
