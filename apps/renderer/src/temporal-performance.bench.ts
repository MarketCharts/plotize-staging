import {readFileSync} from 'node:fs';
import {performance} from 'node:perf_hooks';
import {createTemporalChartStateEvaluator} from './temporal-chart-state';
import {parseVideoInput} from './video-input';

const [inputPath, frameArgument = '1800'] = process.argv.slice(2);
const frameCount = Number(frameArgument);
if (!inputPath || !Number.isInteger(frameCount) || frameCount < 1) {
  throw new Error('Usage: npm run benchmark:temporal -- <video-input.json> [frame-count]');
}
const input = parseVideoInput(JSON.parse(readFileSync(inputPath, 'utf8')));
const timeline = input.chart_spec?.category_timeline ?? [];
if (!timeline.length) throw new Error('Benchmark requires a temporal category chart');
const start = performance.now();
const evaluator = createTemporalChartStateEvaluator(timeline, input.fps, frameCount);
const prepared = performance.now();
let checksum = 0;
for (let frame = 0; frame < frameCount; frame += 1) {
  checksum += evaluator.evaluate(frame).values.reduce((sum, value) => sum + value.value, 0);
}
console.log(JSON.stringify({
  observations: timeline.length,
  categories: timeline[0]!.values.length,
  frames: frameCount,
  preparationMs: prepared - start,
  evaluationMs: performance.now() - prepared,
  checksum,
}, null, 2));
