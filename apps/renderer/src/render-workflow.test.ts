import assert from 'node:assert/strict';
import {mkdtemp, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {getRenderConcurrency, isolatedRenderArgs, readVideoInput, resolveRenderPaths} from './render-workflow';

test('resolves input and output paths from the render command arguments', () => {
  const cwd = path.join(tmpdir(), 'plotize-renderer');
  assert.deepEqual(resolveRenderPaths(['examples/video-input.json', 'out/video.mp4'], cwd), {
    inputPath: path.join(cwd, 'examples', 'video-input.json'),
    outputPath: path.join(cwd, 'out', 'video.mp4'),
  });
});

test('requires an input JSON path and output MP4 path', () => {
  assert.throws(() => resolveRenderPaths(['examples/video-input.json'], process.cwd()), /Usage:/);
});

test('limits local render concurrency only for oversized serialized props', () => {
  assert.equal(getRenderConcurrency(2 * 1024 * 1024), null);
  assert.equal(getRenderConcurrency(2 * 1024 * 1024 + 1), 1);
});

test('only isolated workers opt out of writable caches and shared-memory capture', () => {
  assert.deepEqual(isolatedRenderArgs(undefined), []);
  assert.deepEqual(isolatedRenderArgs('0'), []);
  assert.deepEqual(isolatedRenderArgs('1'), ['--disable-shared-memory-capture', '--bundle-cache=false']);
});

test('reports malformed JSON clearly', async () => {
  const directory = await mkdtemp(path.join(tmpdir(), 'datareel-renderer-'));
  const inputPath = path.join(directory, 'invalid.json');
  await writeFile(inputPath, '{', 'utf8');

  try {
    await assert.rejects(readVideoInput(inputPath), /Input JSON is malformed/);
  } finally {
    await rm(directory, {force: true, recursive: true});
  }
});

test('reports missing input files clearly', async () => {
  await assert.rejects(readVideoInput(path.join(tmpdir(), 'datareel-missing-input.json')), /does not exist/);
});
