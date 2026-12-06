import assert from 'node:assert/strict';
import test from 'node:test';
import {formatReadableDuration} from './duration-formatting';

test('formats ISO durations as concise human-readable chart details', () => {
  assert.equal(formatReadableDuration('P7DT30M1S'), '7 days 30 minutes');
  assert.equal(formatReadableDuration('PT2H15M'), '2 hours 15 minutes');
  assert.equal(formatReadableDuration('PT45S'), '45 seconds');
});
