import assert from 'node:assert/strict';
import test from 'node:test';
import {parseVideoInput, type VideoInput} from './video-input';

const validVideoInput: VideoInput = {
  schema: 'datareel.video-input',
  schema_version: '1.0',
  title: 'Will it rain in Berlin?',
  label: 'Yes',
  unit: 'probability',
  unit_metadata: {},
  formatting: {
    minimum_fraction_digits: 0,
    maximum_fraction_digits: 2,
    use_grouping: true,
  },
  chart_spec: null,
  category_series_ids: {},
  series: [],
  points: [
    {timestamp: '2026-07-09T12:00:00Z', value: 0.42},
    {timestamp: '2026-07-09T12:10:00Z', value: 0.55},
  ],
  highlight: {
    start_timestamp: '2026-07-09T12:00:00Z',
    end_timestamp: '2026-07-09T12:10:00Z',
    start_value: 0.42,
    end_value: 0.55,
    change: 0.13,
    absolute_change: 0.13,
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

test('accepts a valid VideoInput', () => {
  assert.deepEqual(parseVideoInput(validVideoInput), validVideoInput);
});

test('accepts a presentation-only data scale start value', () => {
  const parsed = parseVideoInput({
    ...validVideoInput,
    design_profile: {...validVideoInput.design_profile, data_scale_start: 1000},
  });

  assert.equal(parsed.design_profile.data_scale_start, 1000);
});

test('accepts a line chart without a selected highlight', () => {
  const parsed = parseVideoInput({
    ...validVideoInput,
    highlight: null,
    movements: [],
    primary_movement_id: null,
    visible_movement_ids: null,
  });

  assert.equal(parsed.highlight, null);
  assert.equal(parsed.primary_movement_id, null);
});

test('accepts an independent research story annotation without movement geometry', () => {
  const parsed = parseVideoInput({
    ...validVideoInput,
    story_annotations: [{
      id: 'research-1',
      source_type: 'research',
      start_timestamp: '2026-07-01T00:30:00Z',
      end_timestamp: '2026-07-01T00:30:00Z',
      display_start_timestamp: '2026-07-01T00:20:00Z',
      display_end_timestamp: '2026-07-01T00:40:00Z',
      headline: 'A cited external event',
      related_series_ids: [],
    }],
    highlight_overlays: [{highlight_id: 'research-1', title: 'Event', annotation: 'A cited external event'}],
    highlight_timeline: [{highlight_id: 'research-1', start_seconds: 3, end_seconds: 7, fade_in_seconds: 0.3, fade_out_seconds: 0.3, priority: 0}],
  });

  assert.equal(parsed.movements.length, 0);
  assert.equal(parsed.story_annotations[0]?.source_type, 'research');
  assert.equal(parsed.story_annotations[0]?.display_start_timestamp, '2026-07-01T00:20:00Z');
});

test('accepts a custom manual story without invented movement statistics', () => {
  const parsed = parseVideoInput({
    ...validVideoInput,
    schema_version: '2.0',
    story_annotations: [{
      id: 'custom-1', source_type: 'manual',
      start_timestamp: '2026-07-01T00:12:00Z',
      end_timestamp: '2026-07-01T00:26:00Z',
      headline: 'A custom observation', related_series_ids: [],
    }],
    highlight_overlays: [{highlight_id: 'custom-1', annotation: 'A custom observation'}],
    highlight_timeline: [{highlight_id: 'custom-1', start_seconds: 3, end_seconds: 7, fade_in_seconds: 0.3, fade_out_seconds: 0.3, priority: 0}],
  });
  assert.equal(parsed.movements.length, 0);
  assert.equal(parsed.story_annotations[0]?.source_type, 'manual');
  assert.throws(() => parseVideoInput({...parsed, schema_version: '1.0'}), /manual story annotations require version 2.0/);
});

test('rejects incomplete or reversed research display intervals', () => {
  assert.throws(() => parseVideoInput({
    ...validVideoInput,
    story_annotations: [{
      id: 'research-1',
      source_type: 'research',
      start_timestamp: '2026-07-01T00:30:00Z',
      end_timestamp: '2026-07-01T00:30:00Z',
      display_start_timestamp: '2026-07-01T00:40:00Z',
      display_end_timestamp: '2026-07-01T00:20:00Z',
      headline: 'A cited external event',
      related_series_ids: [],
    }],
  }), /display_end_timestamp: must not precede/);
});

test('accepts a non-overlapping project highlight timeline and design profile', () => {
  const movement = {
    id: 'movement-1',
    start_timestamp: '2026-07-09T12:00:00Z',
    end_timestamp: '2026-07-09T12:10:00Z',
    start_value: 0.42,
    end_value: 0.55,
    change: 0.13,
    absolute_change: 0.13,
    relative_change: 0.13 / 0.42,
    score: 1,
    score_components: {},
    direction: 'increase' as const,
    movement_type: 'custom' as const,
    series_id: 'series-1',
    duration: 'PT10M',
  };
  const parsed = parseVideoInput({
    ...validVideoInput,
    movements: [movement],
    primary_movement_id: movement.id,
    highlight_timeline: [{
      highlight_id: movement.id,
      start_seconds: 5,
      end_seconds: 11,
      fade_in_seconds: 0.35,
      fade_out_seconds: 0.35,
      priority: 0,
    }],
    design_profile: {...validVideoInput.design_profile, accent: '#ff0000'},
  });

  assert.equal(parsed.highlight_timeline[0]?.highlight_id, movement.id);
  assert.equal(parsed.design_profile.accent, '#ff0000');
});

test('reports invalid probability values with their field path', () => {
  const invalidInput = {
    ...validVideoInput,
    points: [{...validVideoInput.points[0], value: 1.1}],
  };

  assert.throws(
    () => parseVideoInput(invalidInput),
    /Invalid video input:\n- points\.0\.value: must be between 0 and 1 for probability series/,
  );
});

test('reports missing highlight fields and invalid render settings', () => {
  const {end_timestamp: _endTimestamp, ...incompleteHighlight} = validVideoInput.highlight!;
  const invalidInput = {
    ...validVideoInput,
    title: '   ',
    points: [],
    highlight: incompleteHighlight,
    width: 0,
  };

  assert.throws(() => parseVideoInput(invalidInput), (error: unknown) => {
    assert.ok(error instanceof Error);
    assert.match(error.message, /title: must be a non-empty string/);
    assert.match(error.message, /highlight\.end_timestamp:/);
    assert.match(error.message, /width:/);
    return true;
  });
});

test('accepts a prepared horizontal bar ChartSpec without line fields', () => {
  const barInput = {
    schema: 'datareel.video-input',
    schema_version: '1.0',
    title: 'Registrations by region',
    label: 'Registrations',
    unit: 'count',
    unit_metadata: {},
    formatting: validVideoInput.formatting,
    chart_spec: {
      schema: 'datareel.chart-spec',
      schema_version: '1.0',
      chart_type: 'horizontal_bar',
      data: {series_id: null, series_ids: [], dataset_id: 'dataset-1', dataset_revision: 1},
      x_field: 'category',
      y_fields: ['registrations'],
      category_field: 'category',
      sort: 'descending',
      top_n: 2,
      bar_data: [
        {category: 'Online', value: 210},
        {category: 'North', value: 120},
      ],
      title: 'Registrations by region',
      labels: {x: 'Region', y: 'Registrations', legend: null},
      unit: 'count',
      unit_metadata: {},
      formatting: validVideoInput.formatting,
      axes: {show_x_axis: true, show_y_axis: true, show_x_grid: false, show_y_grid: true, y_min: null, y_max: null},
      timeframe: null,
      movement_ids: [],
      annotations: [],
      presentation_profile: 'social',
    },
    series: [],
    points: [],
    highlight: null,
    movements: [],
    primary_movement_id: null,
    visible_movement_ids: null,
    width: 1080,
    height: 1920,
    fps: 30,
    duration_seconds: 15,
  };

  const parsed = parseVideoInput(barInput);

  assert.equal(parsed.chart_spec?.chart_type, 'horizontal_bar');
  assert.equal(parsed.points.length, 0);
});

test('rejects bar data that does not respect explicit sort order', () => {
  const barInput = {
    ...validVideoInput,
    unit: 'count',
    chart_spec: {
      schema: 'datareel.chart-spec', schema_version: '1.0', chart_type: 'vertical_bar',
      data: {series_id: null, series_ids: [], dataset_id: 'dataset-1', dataset_revision: 1},
      x_field: 'category', y_fields: ['registrations'], category_field: 'category',
      sort: 'ascending', top_n: null,
      bar_data: [{category: 'A', value: 2}, {category: 'B', value: 1}],
      title: 'Registrations', labels: {x: 'Region', y: 'Registrations', legend: null},
      unit: 'count', unit_metadata: {}, formatting: validVideoInput.formatting,
      axes: {show_x_axis: true, show_y_axis: true, show_x_grid: false, show_y_grid: true, y_min: null, y_max: null},
      timeframe: null, movement_ids: [], annotations: [], presentation_profile: 'social',
    },
    points: [],
    highlight: null,
  };

  assert.throws(() => parseVideoInput(barInput), /ascending bar_data must be sorted by value/);
});

test('accepts a series-backed bar timeline with carry-forward alignment', () => {
  const animatedBarInput = {
    ...validVideoInput,
    chart_spec: {
      schema: 'datareel.chart-spec', schema_version: '1.0', chart_type: 'vertical_bar',
      data: {series_id: 'alpha', series_ids: ['alpha', 'beta'], dataset_id: null, dataset_revision: null},
      x_field: 'market', y_fields: ['value'], category_field: 'market',
      sort: 'none', top_n: null,
      bar_data: [{category: 'Alpha', value: 0.6}, {category: 'Beta', value: 0.8}],
      slice_data: [], category_timeline_alignment: 'union-carry-forward',
      category_timeline: [
        {timestamp: '2026-07-09T12:10:00Z', values: [{category: 'Alpha', value: 0.2}, {category: 'Beta', value: 0.5}]},
        {timestamp: '2026-07-09T12:20:00Z', values: [{category: 'Alpha', value: 0.6}, {category: 'Beta', value: 0.5}]},
        {timestamp: '2026-07-09T12:30:00Z', values: [{category: 'Alpha', value: 0.6}, {category: 'Beta', value: 0.8}]},
      ],
      show_slice_labels: true, show_slice_percentages: true,
      title: 'Example event', labels: {x: 'Market', y: 'Probability', legend: null},
      unit: 'probability', unit_metadata: {}, formatting: validVideoInput.formatting,
      axes: {show_x_axis: true, show_y_axis: true, show_x_grid: false, show_y_grid: true, y_min: 0, y_max: 1},
      timeframe: null, movement_ids: [], annotations: [], presentation_profile: 'social',
    },
    series: [], points: [], highlight: null,
  };

  const parsed = parseVideoInput(animatedBarInput);

  assert.equal(parsed.chart_spec?.category_timeline.length, 3);
  assert.equal(parsed.chart_spec?.category_timeline[1]?.values[1]?.value, 0.5);

  for (const chartType of ['vertical_bar', 'horizontal_bar']) {
    const single = structuredClone(animatedBarInput);
    single.chart_spec.chart_type = chartType;
    single.chart_spec.data.series_ids = ['alpha'];
    single.chart_spec.bar_data = single.chart_spec.bar_data.slice(0, 1);
    for (const frame of single.chart_spec.category_timeline) frame.values = frame.values.slice(0, 1);
    const oneBar = parseVideoInput(single);
    assert.equal(oneBar.chart_spec?.chart_type, chartType);
    assert.equal(oneBar.chart_spec?.bar_data.length, 1);
    assert.deepEqual(oneBar.chart_spec?.category_timeline.map((frame) => frame.values[0]?.value), [0.2, 0.6, 0.6]);
  }
});

test('accepts a pie ChartSpec with verified slices and percentage labels', () => {
  const pieInput = {
    ...validVideoInput,
    unit: 'percent',
    chart_spec: {
      schema: 'datareel.chart-spec', schema_version: '1.0', chart_type: 'pie',
      data: {series_id: null, series_ids: [], dataset_id: 'dataset-1', dataset_revision: 1},
      x_field: 'segment', y_fields: ['share'], category_field: 'segment',
      sort: 'none', top_n: null, bar_data: [],
      slice_data: [{category: 'Product', value: 60}, {category: 'Services', value: 40}],
      show_slice_labels: true, show_slice_percentages: true,
      title: 'Revenue by segment', labels: {x: 'Segment', y: 'Revenue share', legend: null},
      unit: 'percent', unit_metadata: {}, formatting: validVideoInput.formatting,
      axes: {show_x_axis: true, show_y_axis: true, show_x_grid: false, show_y_grid: true, y_min: null, y_max: null},
      timeframe: null, movement_ids: [], annotations: [], presentation_profile: 'social',
    },
    series: [], points: [], highlight: null,
  };

  const parsed = parseVideoInput(pieInput);

  assert.equal(parsed.chart_spec?.chart_type, 'pie');
  assert.equal(parsed.chart_spec?.slice_data.length, 2);
});

test('rejects pie inputs with negative values or excessive categories', () => {
  const invalidPie = {
    ...validVideoInput,
    unit: 'number',
    chart_spec: {
      schema: 'datareel.chart-spec', schema_version: '1.0', chart_type: 'pie',
      data: {series_id: null, series_ids: [], dataset_id: 'dataset-1', dataset_revision: 1},
      x_field: 'segment', y_fields: ['share'], category_field: 'segment',
      sort: 'none', top_n: null, bar_data: [],
      slice_data: [{category: 'A', value: 1}, {category: 'B', value: -1}],
      show_slice_labels: true, show_slice_percentages: true,
      title: 'Invalid', labels: {x: 'Segment', y: 'Share', legend: null},
      unit: 'number', unit_metadata: {}, formatting: validVideoInput.formatting,
      axes: {show_x_axis: true, show_y_axis: true, show_x_grid: false, show_y_grid: true, y_min: null, y_max: null},
      timeframe: null, movement_ids: [], annotations: [], presentation_profile: 'social',
    },
    series: [], points: [], highlight: null,
  };

  assert.throws(() => parseVideoInput(invalidPie), /must be non-negative/);
});

test('accepts generic currency values with explicit metadata', () => {
  const currencyInput = {
    ...validVideoInput,
    unit: 'currency' as const,
    unit_metadata: {currency_code: 'usd'},
    points: [
      {timestamp: '2026-07-09T12:00:00Z', value: 1250},
      {timestamp: '2026-07-09T12:10:00Z', value: 1525.5},
    ],
    highlight: {
      ...validVideoInput.highlight,
      start_value: 1250,
      end_value: 1525.5,
      change: 275.5,
      absolute_change: 275.5,
    },
  };

  const parsed = parseVideoInput(currencyInput);

  assert.equal(parsed.unit, 'currency');
  assert.equal(parsed.points[1]?.value, 1525.5);
});

test('accepts legacy probability input and supplies versioned defaults', () => {
  const {
    schema: _schema,
    schema_version: _schemaVersion,
    unit_metadata: _unitMetadata,
    formatting: _formatting,
    chart_spec: _chartSpec,
    series: _series,
    movements: _movements,
    ...legacyInput
  } = validVideoInput;
  const {
    data_scale_start: _dataScaleStart,
    line_label_size: _lineLabelSize,
    ...legacyDesign
  } = validVideoInput.design_profile;

  const parsed = parseVideoInput({...legacyInput, design_profile: legacyDesign});

  assert.equal(parsed.schema, 'datareel.video-input');
  assert.equal(parsed.design_profile.data_scale_start, null);
  assert.equal(parsed.design_profile.line_label_size, 28);
  assert.equal(parsed.schema_version, '1.0');
  assert.deepEqual(parsed.unit_metadata, {});
  assert.deepEqual(parsed.movements, []);
  assert.equal(parsed.chart_spec, null);
  assert.deepEqual(parsed.series, []);
});

test('accepts a line ChartSpec and rejects incompatible field references', () => {
  const chartSpec = {
    schema: 'datareel.chart-spec' as const,
    schema_version: '1.0' as const,
    chart_type: 'line' as const,
    data: {series_id: 'demo-series', series_ids: ['demo-series'], dataset_id: null, dataset_revision: null},
    x_field: 'timestamp',
    y_fields: ['value'],
    title: 'Will it rain in Berlin?',
    labels: {x: 'Time', y: 'Probability', legend: null},
    unit: 'probability' as const,
    unit_metadata: {},
    formatting: validVideoInput.formatting,
    axes: {
      show_x_axis: true,
      show_y_axis: true,
      show_x_grid: false,
      show_y_grid: true,
      y_min: 0,
      y_max: 1,
    },
    timeframe: {
      start_timestamp: '2026-07-09T12:00:00Z',
      end_timestamp: '2026-07-09T12:10:00Z',
    },
    movement_ids: [],
    annotations: [],
    presentation_profile: 'social' as const,
  };

  assert.equal(parseVideoInput({...validVideoInput, chart_spec: chartSpec}).chart_spec?.chart_type, 'line');
  assert.throws(
    () => parseVideoInput({...validVideoInput, chart_spec: {...chartSpec, x_field: 'value'}}),
    /chart_spec\.x_field: line chart specs require/,
  );
});

test('accepts selected movements and validates their primary ID', () => {
  const input = {
    ...validVideoInput,
    movements: [
      {
        id: 'rise-one',
        start_timestamp: '2026-07-09T12:00:00Z',
        end_timestamp: '2026-07-09T12:10:00Z',
        start_value: 0.42,
        end_value: 0.55,
        change: 0.13,
        absolute_change: 0.13,
        relative_change: 0.3095238095,
        score: 0.7,
        score_components: {absolute_magnitude: 1},
        direction: 'increase',
        movement_type: 'trend',
        series_id: null,
        duration: 'PT10M',
      },
      {
        id: 'fall-one',
        start_timestamp: '2026-07-09T12:10:00Z',
        end_timestamp: '2026-07-09T12:20:00Z',
        start_value: 0.55,
        end_value: 0.4,
        change: -0.15,
        absolute_change: 0.15,
        relative_change: -0.2727272727,
        score: 0.6,
        score_components: {},
        direction: 'decrease',
        movement_type: 'trend',
        series_id: null,
        duration: 'PT10M',
      },
      {
        id: 'rise-two',
        start_timestamp: '2026-07-09T12:20:00Z',
        end_timestamp: '2026-07-09T12:30:00Z',
        start_value: 0.4,
        end_value: 0.7,
        change: 0.3,
        absolute_change: 0.3,
        relative_change: 0.75,
        score: 0.9,
        score_components: {speed: 1},
        direction: 'increase',
        movement_type: 'trend',
        series_id: null,
        duration: 'PT10M',
      },
    ],
    primary_movement_id: 'rise-two',
    visible_movement_ids: ['rise-one', 'fall-one', 'rise-two'],
  };

  const parsed = parseVideoInput(input);

  assert.equal(parsed.primary_movement_id, 'rise-two');
  assert.equal(parsed.movements.length, 3);
});

test('reports invalid primary and visible movement references clearly', () => {
  const input = {
    ...validVideoInput,
    movements: [
      {
        id: 'rise-one',
        start_timestamp: '2026-07-09T12:00:00Z',
        end_timestamp: '2026-07-09T12:10:00Z',
        start_value: 0.42,
        end_value: 0.55,
        change: 0.13,
        absolute_change: 0.13,
        relative_change: 0.3095238095,
        score: 0.7,
        score_components: {},
        direction: 'increase',
        movement_type: 'trend',
        series_id: null,
        duration: 'PT10M',
      },
    ],
    primary_movement_id: 'missing',
    visible_movement_ids: ['missing'],
  };

  assert.throws(() => parseVideoInput(input), (error: unknown) => {
    assert.ok(error instanceof Error);
    assert.match(error.message, /primary_movement_id: must reference a movement/);
    assert.match(error.message, /visible_movement_ids\.0: must reference a movement/);
    return true;
  });
});

test('accepts null optional unit metadata emitted by Python', () => {
  const input = {
    ...validVideoInput,
    unit_metadata: {currency_code: null, custom_label: null},
    primary_movement_id: null,
    visible_movement_ids: null,
  };

  const parsed = parseVideoInput(input);

  assert.equal(parsed.unit, 'probability');
  assert.equal(parsed.primary_movement_id, null);
  assert.equal(parsed.visible_movement_ids, null);
});

test('allows an unspecified currency and rejects malformed timestamps', () => {
  const invalidInput = {
    ...validVideoInput,
    unit: 'currency',
    unit_metadata: {},
    points: [{...validVideoInput.points[0], timestamp: 'July 9, 2026'}],
  };

  assert.throws(() => parseVideoInput(invalidInput), (error: unknown) => {
    assert.ok(error instanceof Error);
    assert.match(error.message, /points\.0\.timestamp:/);
    return true;
  });
});
