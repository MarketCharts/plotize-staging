import assert from 'node:assert/strict';
import test from 'node:test';
import {findUnexpectedBlankFrames} from './frame-diagnostics';

test('identifies isolated black frames between normal light frames', () => {
  assert.deepEqual(findUnexpectedBlankFrames([221, 219, 0, 218, 220], '#f7f4ed'), [2]);
});

test('does not flag an intentionally black presentation profile', () => {
  assert.deepEqual(findUnexpectedBlankFrames([0, 0, 0, 0], '#000000'), []);
});

test('looks for isolated black frames when a gradient has a luminous stop', () => {
  assert.deepEqual(findUnexpectedBlankFrames([219, 0, 218], ['#000000', '#eeeeee']), [1]);
});

test('does not flag ordinary dark chart marks or video endpoints', () => {
  assert.deepEqual(findUnexpectedBlankFrames([222, 17, 222], '#f7f4ed'), []);
  assert.deepEqual(findUnexpectedBlankFrames([0, 220, 0], '#f7f4ed'), []);
});
