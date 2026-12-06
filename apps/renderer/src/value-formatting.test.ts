import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {formatSignedShareChange, formatSignedValue, formatValue, resolveStableDecimalPlaces} from './value-formatting';

const visualFormattingCases = JSON.parse(readFileSync(
  new URL('../../../tests/fixtures/visual-formatting-v1.json', import.meta.url),
  'utf8',
)) as Array<{
  decimal_places: 0 | 1 | 2 | 3 | 4;
  expected: string;
  unit: 'currency' | 'probability' | 'percent' | 'custom';
  unit_metadata: {currency_code: string | null; custom_label: string | null};
  value: number;
}>;
import type {VideoInput} from './video-input';

const baseVideoInput: VideoInput = {
  schema: 'datareel.video-input',
  schema_version: '1.0',
  title: 'Test series',
  label: 'Test label',
  unit: 'number',
  unit_metadata: {currency_code: null, custom_label: null},
  formatting: {
    minimum_fraction_digits: 0,
    maximum_fraction_digits: 2,
    use_grouping: true,
  },
  chart_spec: null,
  category_series_ids: {},
  series: [],
  points: [
    {timestamp: '2026-07-09T12:00:00Z', value: 1},
    {timestamp: '2026-07-09T12:10:00Z', value: 2},
  ],
  highlight: {
    start_timestamp: '2026-07-09T12:00:00Z',
    end_timestamp: '2026-07-09T12:10:00Z',
    start_value: 1,
    end_value: 2,
    change: 1,
    absolute_change: 1,
  },
  movements: [],
  highlight_timeline: [],
  highlight_overlays: [],
  story_annotations: [],
  data_timeline_seconds: null,
  design_profile: {
    schema: 'datareel.design-profile',
    schema_version: '1.0',
    name: 'clean',
    background: '#f7f4ed',
    foreground: '#14213d',
    accent: '#075b63',
    muted: '#4b5563',
    font_family: 'Inter',
    text_weight: 700,
    title_size: null,
    title_color: null,
    title_weight: 800,
    title_stroke_size: 0,
    title_stroke_color: null,
    transparent_background: false,
    title_style_preset: 'clean',
    background_image_artifact_id: null,
    background_image_opacity: 0.3,
    title_placement: 'top',
    legend_placement: 'top',
    highlight_style: 'band',
    spacing: 'regular',
    width: 1080,
    height: 1920,
    fps: 30,
    video_duration_seconds: 15,
    show_source_attribution: true,
    chart_title: null,
    show_chart_title: true,
    show_grid: false,
    show_axis_titles: false,
    axis_label_size: 20,
    axis_title_size: 22,
    axis_label_color: null,
    line_animation_mode: 'full-domain',
    dynamic_axis_scaling: true,
    follow_threshold: 0.78,
    show_highlight_details: true,
    highlight_visuals: {enabled: true, text_placement: 'above_plot', highlight_opacity: 0.12, zone_color: null, text_color: null, non_highlighted_opacity: 0.38, show_technical_details: false, fade_in_seconds: 0.3, fade_out_seconds: 0.3, minimum_hold_seconds: 2, animation_duration_seconds: 3},
    series_styles: {},
    line_thickness: 2.5,
    line_label_size: 21,
    line_label_color_mode: 'series',
    line_label_color: null,
    bar_corner_radius: 8,
    bar_orientation: null,
    show_bar_axes: true,
    bar_race_enabled: false,
    bar_race_top_n: 5,
    pie_spacing: 0,
    donut_inner_radius: 0.58,
    data_scale_start: null,
  },
  source_attribution: null,
  width: 1080,
  height: 1920,
  fps: 30,
  duration_seconds: 15,
};

test('formats probability values as percentages', () => {
  const input: VideoInput = {...baseVideoInput, unit: 'probability'};

  assert.equal(formatValue(0.52, input), '52%');
});

test('uses project decimal places and optional presentation overrides', () => {
  const input: VideoInput = {
    ...baseVideoInput,
    unit: 'custom',
    unit_metadata: {currency_code: null, custom_label: 'kg'},
    design_profile: {
      ...baseVideoInput.design_profile,
      value_format: {decimal_places: 1, custom_prefix: 'Value: ', custom_suffix: null},
    },
  };

  assert.equal(formatValue(12.456, input), 'Value: 12.5 kg');
});

test('formats currency-like values using the currency metadata', () => {
  const input: VideoInput = {
    ...baseVideoInput,
    unit: 'currency',
    unit_metadata: {currency_code: 'EUR', custom_label: null},
    formatting: {...baseVideoInput.formatting, minimum_fraction_digits: 2},
  };

  assert.equal(formatValue(1234567.8, input), '€1,234,567.80');
});

test('keeps legacy counts readable with the shared decimal setting', () => {
  const input: VideoInput = {
    ...baseVideoInput,
    unit: 'count',
    formatting: {...baseVideoInput.formatting, minimum_fraction_digits: 2},
  };

  assert.equal(formatValue(1234.6, input), '1,234.6');
});

test('resolves auto precision once for every animated bar frame', () => {
  const input: VideoInput = {...baseVideoInput, unit: 'percent'};
  const digits = resolveStableDecimalPlaces([59, 59.23, 61.4], input);

  assert.equal(digits, 1);
  assert.equal(formatValue(59, input, digits), '59.0%');
  assert.equal(formatValue(59.23, input, digits), '59.2%');
});

test('uses zero stable decimals for count-like values', () => {
  const input: VideoInput = {...baseVideoInput, unit: 'count'};
  assert.equal(resolveStableDecimalPlaces([10, 11.2, 12.8], input), 0);
});

test('formats probability changes as signed percentage points', () => {
  assert.equal(formatSignedValue(-0.125, {...baseVideoInput, unit: 'probability'}), '-12.5% percentage points');
});

test('formats share changes as percentages regardless of source unit', () => {
  assert.equal(formatSignedShareChange(0.16), '+16%');
  assert.equal(formatSignedShareChange(-0.08), '-8%');
});

test('matches the Python final-visual formatting golden fixture', () => {
  for (const item of visualFormattingCases) {
    const input: VideoInput = {
      ...baseVideoInput,
      unit: item.unit,
      unit_metadata: item.unit_metadata,
      design_profile: {
        ...baseVideoInput.design_profile,
        value_format: {decimal_places: item.decimal_places, custom_prefix: null, custom_suffix: null},
      },
    };
    assert.equal(formatValue(item.value, input), item.expected);
  }
});
