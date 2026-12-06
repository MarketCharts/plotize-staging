import assert from 'node:assert/strict';
import test from 'node:test';
import {getResolvedPlotBounds, isFinalDataFrame} from './visual-spec';
import {parseVideoInput} from './video-input';
import sample from '../examples/video-input.json';

test('uses the resolved normalized plot box when one is supplied', () => {
  const input = parseVideoInput({...sample, visual_spec: {
    schema: 'datareel.resolved-chart-visual', schema_version: '1.0',
    canvas: {width: 1080, height: 1920, background: '#ffffff'},
    layout: {
      title_box: {x: 0.05, y: 0.05, width: 0.8, height: 0.05},
      story_text_box: {x: 0.1, y: 0.12, width: 0.8, height: 0.05},
      plot_box: {x: 0.2, y: 0.25, width: 0.6, height: 0.4},
      current_date_box: {x: 0.1, y: 0.7, width: 0.8, height: 0.04},
      legend_box: {x: 0.1, y: 0.75, width: 0.8, height: 0.1},
      source_box: {x: 0.05, y: 0.92, width: 0.8, height: 0.03},
    },
    typography: {font_family: 'Inter', title_size: 72, axis_size: 20, label_size: 20, value_size: 20, source_size: 14, title_weight: 800, line_width: 3},
  }});
  assert.deepEqual(getResolvedPlotBounds(input), {x: 216, y: 480, width: 648, height: 768});
});

test('holds only the final source state after the last data frame', () => {
  const input = parseVideoInput(sample);
  assert.equal(isFinalDataFrame(input.fps * input.duration_seconds - 1, input), true);
  assert.equal(isFinalDataFrame(0, input), false);
});
