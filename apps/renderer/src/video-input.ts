import {z} from 'zod';

const iso8601Timestamp = z.iso
  .datetime({offset: true})
  .refine(
    (timestamp) => !Number.isNaN(Date.parse(timestamp)),
    'must be a valid ISO-8601 timestamp',
  );

const nonEmptyString = z
  .string()
  .refine((value) => value.trim().length > 0, 'must be a non-empty string');

const finiteNumber = z.number().finite();

export const SeriesUnitSchema = z.enum([
  'probability',
  'percent',
  'currency',
  // Legacy renderer inputs may still use count. ProjectSpec normalizes it.
  'count',
  'number',
  'custom',
]);

export const UnitMetadataSchema = z.object({
  currency_code: z.string().regex(/^[A-Za-z]{3}$/, 'must be a three-letter ISO 4217 code').nullable().optional(),
  currency_unspecified: z.boolean().optional(),
  custom_label: nonEmptyString.nullable().optional(),
}).default({});

export const SeriesFormattingSchema = z.object({
  minimum_fraction_digits: z.number().int().min(0).max(6).default(0),
  maximum_fraction_digits: z.number().int().min(0).max(6).default(2),
  use_grouping: z.boolean().default(true),
}).refine(
  (formatting) => formatting.minimum_fraction_digits <= formatting.maximum_fraction_digits,
  'minimum_fraction_digits must not exceed maximum_fraction_digits',
);

export const PricePointSchema = z.object({
  timestamp: iso8601Timestamp,
  value: finiteNumber,
});

export const TimeSeriesSchema = z.object({
  schema: z.literal('datareel.time-series').default('datareel.time-series'),
  schema_version: z.literal('1.0').default('1.0'),
  source: nonEmptyString,
  label: nonEmptyString,
  unit: SeriesUnitSchema,
  unit_metadata: UnitMetadataSchema,
  formatting: SeriesFormattingSchema.default({
    minimum_fraction_digits: 0,
    maximum_fraction_digits: 2,
    use_grouping: true,
  }),
  points: z.array(PricePointSchema).min(1),
});

export const HighlightSchema = z.object({
  start_timestamp: iso8601Timestamp,
  end_timestamp: iso8601Timestamp,
  start_value: z.number().finite(),
  end_value: z.number().finite(),
  change: z.number().finite(),
  absolute_change: z.number().finite(),
});

export const MovementSchema = z.object({
  id: nonEmptyString,
  start_timestamp: iso8601Timestamp,
  end_timestamp: iso8601Timestamp,
  start_value: finiteNumber,
  end_value: finiteNumber,
  change: finiteNumber,
  absolute_change: finiteNumber,
  relative_change: finiteNumber.nullable(),
  score: finiteNumber,
  score_components: z.record(nonEmptyString, finiteNumber.nullable()).default({}),
  direction: z.enum(['increase', 'decrease', 'unchanged']),
  movement_type: z.enum([
    'largest_absolute_change',
    'largest_increase',
    'largest_decrease',
    'trend',
    'all_time_high',
    'all_time_low',
    'turning_point',
    'volatility_spike',
    'crossover',
    'custom',
  ]),
  series_id: nonEmptyString.nullable(),
  duration: z.iso.duration(),
}).superRefine((movement, context) => {
  if (Date.parse(movement.end_timestamp) < Date.parse(movement.start_timestamp)) {
    context.addIssue({
      code: 'custom',
      message: 'end_timestamp must not be earlier than start_timestamp',
      path: ['end_timestamp'],
    });
  }
  if (!nearlyEqual(movement.change, movement.end_value - movement.start_value)) {
    context.addIssue({
      code: 'custom',
      message: 'change must equal end_value minus start_value',
      path: ['change'],
    });
  }
  if (!nearlyEqual(movement.absolute_change, Math.abs(movement.change))) {
    context.addIssue({
      code: 'custom',
      message: 'absolute_change must equal abs(change)',
      path: ['absolute_change'],
    });
  }
  const expectedDirection = movement.change > 0
    ? 'increase'
    : movement.change < 0
      ? 'decrease'
      : 'unchanged';
  if (movement.direction !== expectedDirection) {
    context.addIssue({
      code: 'custom',
      message: 'direction must agree with change',
      path: ['direction'],
    });
  }
});

export const ChartDataReferenceSchema = z.object({
  series_id: nonEmptyString.nullable().default(null),
  series_ids: z.array(nonEmptyString).default([]),
  dataset_id: nonEmptyString.nullable().default(null),
  dataset_revision: z.number().int().positive().nullable().default(null),
}).superRefine((reference, context) => {
  if (reference.dataset_revision != null && reference.dataset_id == null) {
    context.addIssue({
      code: 'custom',
      message: 'dataset_revision requires dataset_id',
      path: ['dataset_revision'],
    });
  }
  if (new Set(reference.series_ids).size !== reference.series_ids.length) {
    context.addIssue({code: 'custom', message: 'series_ids must be unique', path: ['series_ids']});
  }
  if (reference.series_id != null && !reference.series_ids.includes(reference.series_id)) {
    context.addIssue({code: 'custom', message: 'series_id must be included in series_ids', path: ['series_id']});
  }
});

export const ChartLabelsSchema = z.object({
  x: nonEmptyString,
  y: nonEmptyString,
  legend: nonEmptyString.nullable().default(null),
});

export const AxisSettingsSchema = z.object({
  show_x_axis: z.boolean().default(true),
  show_y_axis: z.boolean().default(true),
  show_x_grid: z.boolean().default(false),
  show_y_grid: z.boolean().default(true),
  y_min: finiteNumber.nullable().default(null),
  y_max: finiteNumber.nullable().default(null),
}).superRefine((axes, context) => {
  if ((axes.y_min == null) !== (axes.y_max == null)) {
    context.addIssue({
      code: 'custom',
      message: 'y_min and y_max must be supplied together',
      path: ['y_min'],
    });
  }
  if (axes.y_min != null && axes.y_max != null && axes.y_min >= axes.y_max) {
    context.addIssue({
      code: 'custom',
      message: 'y_min must be less than y_max',
      path: ['y_min'],
    });
  }
});

export const SelectedTimeframeSchema = z.object({
  start_timestamp: iso8601Timestamp,
  end_timestamp: iso8601Timestamp,
}).superRefine((timeframe, context) => {
  if (Date.parse(timeframe.end_timestamp) < Date.parse(timeframe.start_timestamp)) {
    context.addIssue({
      code: 'custom',
      message: 'end_timestamp must not be earlier than start_timestamp',
      path: ['end_timestamp'],
    });
  }
});

export const ChartAnnotationSchema = z.object({
  id: nonEmptyString,
  kind: z.enum(['movement', 'note']),
  label: nonEmptyString.nullable().default(null),
  movement_id: nonEmptyString.nullable().default(null),
}).superRefine((annotation, context) => {
  if (annotation.kind === 'movement' && annotation.movement_id == null) {
    context.addIssue({
      code: 'custom',
      message: 'movement annotations require movement_id',
      path: ['movement_id'],
    });
  }
  if (annotation.kind === 'note' && annotation.movement_id != null) {
    context.addIssue({
      code: 'custom',
      message: 'note annotations must not reference a movement',
      path: ['movement_id'],
    });
  }
});

export const BarDatumSchema = z.object({
  category: nonEmptyString,
  value: finiteNumber,
});

export const SliceDatumSchema = z.object({
  category: nonEmptyString,
  value: finiteNumber.nonnegative('must be non-negative'),
});

export const CategoryTimelineFrameSchema = z.object({
  timestamp: iso8601Timestamp,
  values: z.array(BarDatumSchema).min(1),
});

export const HighlightTimelineEntrySchema = z.object({
  highlight_id: nonEmptyString,
  start_seconds: finiteNumber.nonnegative(),
  end_seconds: finiteNumber.positive(),
  fade_in_seconds: finiteNumber.nonnegative(),
  fade_out_seconds: finiteNumber.nonnegative(),
  priority: z.number().int().nonnegative(),
}).superRefine((entry, context) => {
  const duration = entry.end_seconds - entry.start_seconds;
  if (duration <= 0) {
    context.addIssue({
      code: 'custom',
      message: 'end_seconds must be greater than start_seconds',
      path: ['end_seconds'],
    });
  }
  if (entry.fade_in_seconds + entry.fade_out_seconds > duration) {
    context.addIssue({
      code: 'custom',
      message: 'fade durations must fit inside the highlight interval',
      path: ['fade_out_seconds'],
    });
  }
});

export const HighlightOverlaySchema = z.object({
  highlight_id: nonEmptyString,
  title: nonEmptyString.nullable().default(null),
  annotation: z.string().max(500).nullable().default(null),
});

export const StoryAnnotationSchema = z.object({
  id: nonEmptyString,
  source_type: z.enum(['movement', 'research', 'manual']),
  start_timestamp: iso8601Timestamp,
  end_timestamp: iso8601Timestamp,
  display_start_timestamp: iso8601Timestamp.nullable().optional(),
  display_end_timestamp: iso8601Timestamp.nullable().optional(),
  headline: nonEmptyString.max(500),
  related_series_ids: z.array(nonEmptyString).default([]),
}).superRefine((annotation, context) => {
  if (Date.parse(annotation.end_timestamp) < Date.parse(annotation.start_timestamp)) {
    context.addIssue({code: 'custom', message: 'end_timestamp must not precede start_timestamp', path: ['end_timestamp']});
  }
  if ((annotation.display_start_timestamp == null) !== (annotation.display_end_timestamp == null)) {
    context.addIssue({
      code: 'custom',
      path: ['display_end_timestamp'],
      message: 'display timestamps must be provided together',
    });
  }
  if (
    annotation.display_start_timestamp != null
    && annotation.display_end_timestamp != null
    && Date.parse(annotation.display_end_timestamp) < Date.parse(annotation.display_start_timestamp)
  ) {
    context.addIssue({
      code: 'custom',
      path: ['display_end_timestamp'],
      message: 'must not precede display_start_timestamp',
    });
  }
  if (new Set(annotation.related_series_ids).size !== annotation.related_series_ids.length) {
    context.addIssue({code: 'custom', message: 'related_series_ids must be unique', path: ['related_series_ids']});
  }
});

export const DesignProfileSchema = z.object({
  schema: z.literal('datareel.design-profile').default('datareel.design-profile'),
  schema_version: z.literal('1.0').default('1.0'),
  name: z.enum(['clean', 'dark', 'editorial', 'social', 'minimal']),
  background: nonEmptyString,
  foreground: nonEmptyString,
  accent: nonEmptyString,
  muted: nonEmptyString,
  font_family: nonEmptyString,
  text_weight: z.union([z.literal(400), z.literal(500), z.literal(600), z.literal(700), z.literal(800), z.literal(900)]).default(700),
  title_size: z.number().min(24).max(140).nullable().default(null),
  title_color: z.string().regex(/^#[0-9a-fA-F]{3,8}$/).nullable().default(null),
  title_weight: z.union([z.literal(400), z.literal(500), z.literal(600), z.literal(700), z.literal(800), z.literal(900)]).default(800),
  title_stroke_size: z.number().min(0).max(12).default(0),
  title_stroke_color: z.string().regex(/^#[0-9a-fA-F]{3,8}$/).nullable().default(null),
  transparent_background: z.boolean().default(false),
  // Accepted only so renderer inputs produced from older saved projects remain valid.
  title_style_preset: z.enum(['clean', 'bold', 'compact', 'editorial']).default('clean'),
  background_image_artifact_id: nonEmptyString.nullable().default(null),
  background_image_opacity: z.number().min(0.05).max(1).default(0.3),
  title_placement: z.enum(['top', 'overlay']).default('top'),
  legend_placement: z.enum(['top', 'right', 'bottom']).default('top'),
  highlight_style: z.enum(['band', 'outline']).default('band'),
  spacing: z.enum(['compact', 'regular', 'generous']).default('regular'),
  width: z.number().int().positive().default(1080),
  height: z.number().int().positive().default(1920),
  fps: z.number().int().positive().default(30),
  video_duration_seconds: z.number().min(1).max(600).default(15),
  show_source_attribution: z.boolean().default(true),
  chart_title: z.string().max(240).nullable().default(null),
  show_chart_title: z.boolean().default(true),
  show_grid: z.boolean().default(false),
  show_axis_titles: z.boolean().default(false),
  axis_label_size: z.number().min(10).max(48).default(26),
  axis_title_size: z.number().min(10).max(56).default(24),
  axis_label_color: z.string().regex(/^#[0-9a-fA-F]{3,8}$/).nullable().default(null),
  line_animation_mode: z.enum(['full-domain', 'expanding-domain']).default('expanding-domain'),
  dynamic_axis_scaling: z.boolean().default(true),
  axis_minimum: finiteNumber.nullable().optional(),
  follow_threshold: z.number().min(0.65).max(0.9).default(0.78),
  show_highlight_details: z.boolean().default(false),
  highlight_visuals: z.object({
    enabled: z.boolean().default(true),
    text_placement: z.enum(['above_plot', 'below_plot']).default('above_plot'),
    highlight_opacity: z.number().min(0.02).max(0.5).default(0.12),
    zone_color: z.string().regex(/^#[0-9a-fA-F]{3,8}$/).nullable().default(null),
    text_color: z.string().regex(/^#[0-9a-fA-F]{3,8}$/).nullable().default(null),
    non_highlighted_opacity: z.number().min(0.1).max(1).default(0.38),
    show_technical_details: z.boolean().default(false),
    fade_in_seconds: z.number().min(0).max(3).default(0.3),
    fade_out_seconds: z.number().min(0).max(3).default(0.3),
    minimum_hold_seconds: z.number().min(0.5).max(10).default(2),
    animation_duration_seconds: z.number().min(1).max(10).default(3),
  }).default({
    enabled: true,
    text_placement: 'above_plot',
    highlight_opacity: 0.12,
    zone_color: null,
    text_color: null,
    non_highlighted_opacity: 0.38,
    show_technical_details: false,
    fade_in_seconds: 0.3,
    fade_out_seconds: 0.3,
    minimum_hold_seconds: 2,
    animation_duration_seconds: 3,
  }),
  series_styles: z.record(z.string(), z.object({
    color: z.string().regex(/^#[0-9a-fA-F]{3,8}$/).nullable().default(null),
    display_name: nonEmptyString.nullable().default(null),
    image_artifact_id: nonEmptyString.nullable().default(null),
  })).default({}),
  line_thickness: z.number().min(1).max(16).default(2.5),
  line_label_size: z.number().min(10).max(112).default(28),
  line_label_color_mode: z.enum(['series', 'custom']).default('series'),
  line_label_color: z.string().regex(/^#[0-9a-fA-F]{3,8}$/).nullable().default(null),
  bar_corner_radius: z.number().nonnegative().max(100).default(8),
  bar_orientation: z.enum(['horizontal', 'vertical']).nullable().default(null),
  show_bar_axes: z.boolean().default(true),
  bar_race_enabled: z.boolean().default(true),
  bar_race_top_n: z.number().int().min(1).max(20).default(5),
  pie_spacing: z.number().nonnegative().max(20).default(0),
  donut_inner_radius: z.number().positive().lt(0.9).default(0.58),
  data_scale_start: z.number().positive().nullable().default(null),
  value_format: z.object({
    decimal_places: z.union([z.literal('auto'), z.literal(0), z.literal(1), z.literal(2), z.literal(3), z.literal(4)]).default('auto'),
    custom_prefix: z.string().max(40).nullable().default(null),
    custom_suffix: z.string().max(40).nullable().default(null),
  }).optional(),
}).default({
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
  axis_label_size: 26,
  axis_title_size: 24,
  axis_label_color: null,
  line_animation_mode: 'expanding-domain',
  dynamic_axis_scaling: true,
  follow_threshold: 0.78,
  show_highlight_details: false,
  highlight_visuals: {
    enabled: true,
    text_placement: 'above_plot',
    highlight_opacity: 0.12,
    zone_color: null,
    text_color: null,
    non_highlighted_opacity: 0.38,
    show_technical_details: false,
    fade_in_seconds: 0.3,
    fade_out_seconds: 0.3,
    minimum_hold_seconds: 2,
    animation_duration_seconds: 3,
  },
  series_styles: {},
  line_thickness: 2.5,
  line_label_size: 28,
  line_label_color_mode: 'series',
  line_label_color: null,
  bar_corner_radius: 8,
  bar_orientation: null,
  show_bar_axes: true,
  bar_race_enabled: true,
  bar_race_top_n: 5,
  pie_spacing: 0,
  donut_inner_radius: 0.58,
  data_scale_start: null,
});

export const ResolvedVisualRectSchema = z.object({
  x: z.number().min(0).max(1),
  y: z.number().min(0).max(1),
  width: z.number().positive().max(1),
  height: z.number().positive().max(1),
}).superRefine((rect, context) => {
  if (rect.x + rect.width > 1.000001 || rect.y + rect.height > 1.000001) {
    context.addIssue({code: 'custom', message: 'must fit inside the normalized canvas'});
  }
});

export const ResolvedVisualTickSchema = z.object({
  value: z.union([finiteNumber, iso8601Timestamp]),
  label: nonEmptyString,
  position: z.number().min(0).max(1),
});

export const ResolvedVisualAxesSchema = z.object({
  x_domain: z.tuple([iso8601Timestamp, iso8601Timestamp]).nullable().default(null),
  y_domain: z.tuple([finiteNumber, finiteNumber]).nullable().default(null),
  upward_scale: z.object({minimum: finiteNumber, padding: finiteNumber.positive()}).nullable().default(null),
  x_ticks: z.array(ResolvedVisualTickSchema).default([]),
  y_ticks: z.array(ResolvedVisualTickSchema).default([]),
  show_top_border: z.boolean().default(false),
  show_right_border: z.boolean().default(false),
  show_grid: z.boolean().default(false),
});

export const ResolvedVisualSeriesSchema = z.object({
  id: nonEmptyString,
  label: nonEmptyString,
  color: z.string().regex(/^#[0-9a-fA-F]{3,8}$/),
  value: finiteNumber,
  formatted_value: nonEmptyString,
});

export const ResolvedVisualLabelSchema = z.object({
  id: nonEmptyString,
  text: nonEmptyString,
  lines: z.array(z.string()).default([]),
  x: z.number().min(0).max(1),
  y: z.number().min(0).max(1),
  color: z.string().regex(/^#[0-9a-fA-F]{3,8}$/),
  anchor_x: z.number().min(0).max(1).nullable().default(null),
  anchor_y: z.number().min(0).max(1).nullable().default(null),
  displaced: z.boolean().default(false),
  width: finiteNumber.min(0).max(1).default(0),
  height: finiteNumber.min(0).max(1).default(0),
});

export const ResolvedVisualBarSchema = z.object({
  orientation: z.enum(['horizontal', 'vertical']),
  show_axes: z.boolean().default(true),
  corner_radius: finiteNumber.nonnegative(),
  race_enabled: z.boolean().default(false),
  width_ratio: finiteNumber.positive().lt(1).default(0.68),
  value_label_gap: finiteNumber.nonnegative().default(12),
  value_label_height: finiteNumber.positive().default(34),
  category_label_gap: finiteNumber.nonnegative().default(12),
  category_line_height: finiteNumber.positive().default(32.48),
  category_lines: z.record(z.string(), z.array(z.string())).default({}),
  race_top_n: z.number().int().min(1).max(20),
  slot_count: z.number().int().positive(),
  category_label_width: z.number().min(0).max(1),
  value_label_width: z.number().min(0).max(1),
});

export const ResolvedChartVisualSpecSchema = z.object({
  schema: z.literal('datareel.resolved-chart-visual').default('datareel.resolved-chart-visual'),
  schema_version: z.literal('1.0').default('1.0'),
  canvas: z.object({
    width: z.number().int().positive(),
    height: z.number().int().positive(),
    background: nonEmptyString,
  }),
  background_gradient: z.object({
    kind: z.enum(['linear', 'radial']),
    x1: finiteNumber,
    y1: finiteNumber,
    x2: finiteNumber,
    y2: finiteNumber,
    radius: finiteNumber.positive(),
    stops: z.array(z.object({
      color: z.string().regex(/^#[0-9a-fA-F]{6}$/),
      position: finiteNumber.min(0).max(1),
    })).min(2).max(8),
  }).nullable().optional(),
  background_image_png: z.string().max(48 * 1024 * 1024)
    .regex(/^[A-Za-z0-9+/]+={0,2}$/).nullable().optional(),
  time_axis: z.object({
    source: z.array(finiteNumber).min(2),
    display: z.array(finiteNumber).min(2),
  }).refine(({source, display}) => source.length === display.length &&
    [source, display].every(axis => axis.every((value, index) => index === 0 || value > axis[index - 1]!)),
  {message: 'Time axis coordinates must be strictly increasing and paired'}).nullable().optional(),
  time_axis_label: z.string().nullable().optional(),
  layout: z.object({
    title_box: ResolvedVisualRectSchema,
    story_text_box: ResolvedVisualRectSchema,
    plot_box: ResolvedVisualRectSchema,
    current_date_box: ResolvedVisualRectSchema,
    legend_box: ResolvedVisualRectSchema,
    source_box: ResolvedVisualRectSchema,
    x_axis_title_box: ResolvedVisualRectSchema.optional(),
    y_axis_title_box: ResolvedVisualRectSchema.optional(),
  }),
  typography: z.object({
    font_family: nonEmptyString,
    font_css: z.string().optional(),
    title_size: finiteNumber.positive(),
    axis_size: finiteNumber.positive(),
    axis_title_size: finiteNumber.positive().optional(),
    current_date_size: finiteNumber.positive().optional(),
    label_size: finiteNumber.positive(),
    value_size: finiteNumber.positive(),
    source_size: finiteNumber.positive(),
    text_weight: z.number().int().positive().default(700),
    title_weight: z.number().int().positive(),
    title_color: nonEmptyString.default('#14213d'),
    title_stroke_size: z.number().min(0).default(0),
    title_stroke_color: nonEmptyString.default('#ffffff'),
    title_alignment: z.enum(['left', 'center']).default('center'),
    title_background_opacity: z.number().min(0).max(1).default(0),
    title_line_height: finiteNumber.positive().default(1.08),
    title_letter_spacing: finiteNumber.default(0),
    line_width: finiteNumber.positive(),
  }),
  axes: ResolvedVisualAxesSchema.nullable().default(null),
  series: z.array(ResolvedVisualSeriesSchema).default([]),
  labels: z.array(ResolvedVisualLabelSchema).default([]),
  title: z.object({
    lines: z.array(z.string()).min(1),
    font_size: finiteNumber.positive(),
    line_height: finiteNumber.positive(),
    first_baseline: finiteNumber.nonnegative(),
  }).nullable().default(null),
  line_labels: z.array(z.object({
    id: nonEmptyString,
    name_lines: z.array(z.string()).min(1),
    value_inline: z.boolean(),
    width: finiteNumber.positive().max(1),
    height: finiteNumber.positive().max(1),
    icon_size: z.number().int().min(0).max(72).default(0),
    icon_gap: z.number().int().min(0).max(20).default(0),
  })).default([]),
  series_icons_png: z.record(z.string(), z.string().max(150000)
    .regex(/^[A-Za-z0-9+/]+={0,2}$/)).default({}),
  text_metrics: z.record(z.string(), z.record(z.string(), finiteNumber.nonnegative())).default({}),
  category_order: z.array(nonEmptyString).default([]),
  final_timestamp: iso8601Timestamp.nullable().default(null),
  current_date_text: nonEmptyString.nullable().default(null),
  source_text: nonEmptyString.nullable().default(null),
  bar: ResolvedVisualBarSchema.nullable().default(null),
  pie: z.object({
    center_x: z.number().min(0).max(1),
    center_y: z.number().min(0).max(1),
    outer_radius: z.number().positive().max(1),
    inner_radius: z.number().min(0).lt(1),
    start_angle: finiteNumber,
    clockwise: z.boolean(),
    label_bounds: ResolvedVisualRectSchema.nullable().default(null),
    label_maximum_width: z.number().positive().max(1).nullable().default(null),
    label_widths: z.record(nonEmptyString, finiteNumber.positive()).default({}),
    label_text_widths: z.record(nonEmptyString, finiteNumber.nonnegative()).default({}),
    label_font_size: finiteNumber.positive().nullable().default(null),
    label_heights: z.record(nonEmptyString, finiteNumber.positive()).default({}),
    label_gap: z.number().positive().max(1).nullable().default(null),
  }).nullable().default(null),
  debug: z.boolean().default(false),
});

export const ChartSpecSchema = z.object({
  schema: z.literal('datareel.chart-spec').default('datareel.chart-spec'),
  schema_version: z.literal('1.0').default('1.0'),
  chart_type: z.enum(['line', 'vertical_bar', 'horizontal_bar', 'pie', 'donut']).default('line'),
  data: ChartDataReferenceSchema,
  x_field: nonEmptyString,
  y_fields: z.array(nonEmptyString).min(1).max(1),
  category_field: nonEmptyString.nullable().default(null),
  sort: z.enum(['none', 'ascending', 'descending']).default('none'),
  top_n: z.number().int().positive().nullable().default(null),
  bar_data: z.array(BarDatumSchema).default([]),
  slice_data: z.array(SliceDatumSchema).default([]),
  category_timeline_alignment: z.literal('union-carry-forward').nullable().default(null),
  category_timeline: z.array(CategoryTimelineFrameSchema).default([]),
  show_slice_labels: z.boolean().default(true),
  show_slice_percentages: z.boolean().default(true),
  title: nonEmptyString,
  labels: ChartLabelsSchema,
  unit: SeriesUnitSchema,
  unit_metadata: UnitMetadataSchema,
  formatting: SeriesFormattingSchema.default({
    minimum_fraction_digits: 0,
    maximum_fraction_digits: 2,
    use_grouping: true,
  }),
  axes: AxisSettingsSchema.default({
    show_x_axis: true,
    show_y_axis: true,
    show_x_grid: false,
    show_y_grid: true,
    y_min: null,
    y_max: null,
  }),
  timeframe: SelectedTimeframeSchema.nullable().default(null),
  movement_ids: z.array(nonEmptyString).default([]),
  annotations: z.array(ChartAnnotationSchema).default([]),
  presentation_profile: z.enum(['social', 'report', 'embed', 'custom']).default('social'),
}).superRefine((chartSpec, context) => {
  if (chartSpec.chart_type === 'line') {
    if (chartSpec.x_field !== 'timestamp' || chartSpec.y_fields.length !== 1 || chartSpec.y_fields[0] !== 'value') {
      context.addIssue({
        code: 'custom',
        message: "line chart specs require x_field 'timestamp' and y_fields ['value']",
        path: ['x_field'],
      });
    }
    if (chartSpec.data.series_ids.length === 0) {
      context.addIssue({code: 'custom', message: 'line chart specs require data.series_ids', path: ['data', 'series_ids']});
    }
    if (chartSpec.timeframe == null) {
      context.addIssue({code: 'custom', message: 'line chart specs require timeframe', path: ['timeframe']});
    }
    if (chartSpec.category_field != null || chartSpec.bar_data.length > 0 || chartSpec.slice_data.length > 0 || chartSpec.category_timeline.length > 0 || chartSpec.category_timeline_alignment != null) {
      context.addIssue({code: 'custom', message: 'line chart specs must not include category chart fields', path: ['bar_data']});
    }
  } else if (chartSpec.chart_type === 'vertical_bar' || chartSpec.chart_type === 'horizontal_bar') {
    const hasDataset = chartSpec.data.dataset_id != null && chartSpec.data.dataset_revision != null;
    const hasSeries = chartSpec.data.series_ids.length > 0;
    if (hasDataset === hasSeries) {
      context.addIssue({code: 'custom', message: 'bar chart specs require exactly one Dataset or time-series reference', path: ['data']});
    }
    if (hasDataset && chartSpec.data.series_id != null) {
      context.addIssue({code: 'custom', message: 'bar Dataset chart specs must not reference a primary series', path: ['data', 'series_id']});
    }
    if (chartSpec.category_field == null || chartSpec.x_field !== chartSpec.category_field || chartSpec.y_fields.length !== 1) {
      context.addIssue({code: 'custom', message: 'bar chart fields require one category and one measure', path: ['x_field']});
    }
    if (chartSpec.category_field === chartSpec.y_fields[0]) {
      context.addIssue({code: 'custom', message: 'bar category_field and measure field must differ', path: ['category_field']});
    }
    if (chartSpec.bar_data.length === 0) {
      context.addIssue({code: 'custom', message: 'bar chart specs require bar_data', path: ['bar_data']});
    }
    if (chartSpec.timeframe != null) {
      context.addIssue({code: 'custom', message: 'bar chart specs must not include timeframe', path: ['timeframe']});
    }
    if (chartSpec.slice_data.length > 0) {
      context.addIssue({code: 'custom', message: 'bar chart specs must not include slice_data', path: ['slice_data']});
    }
    const categories = chartSpec.bar_data.map((datum) => datum.category);
    if (new Set(categories).size !== categories.length) {
      context.addIssue({code: 'custom', message: 'bar chart categories must be unique', path: ['bar_data']});
    }
    if (chartSpec.top_n != null && chartSpec.bar_data.length > chartSpec.top_n) {
      context.addIssue({code: 'custom', message: 'bar_data must already respect top_n', path: ['bar_data']});
    }
    const values = chartSpec.bar_data.map((datum) => datum.value);
    const expectedValues = [...values].sort((first, second) => chartSpec.sort === 'descending' ? second - first : first - second);
    if (chartSpec.sort !== 'none' && values.some((value, index) => value !== expectedValues[index])) {
      context.addIssue({code: 'custom', message: `${chartSpec.sort} bar_data must be sorted by value`, path: ['bar_data']});
    }
  } else {
    const hasDataset = chartSpec.data.dataset_id != null && chartSpec.data.dataset_revision != null;
    const hasSeries = chartSpec.data.series_ids.length > 0;
    if (hasDataset === hasSeries) {
      context.addIssue({code: 'custom', message: 'pie chart specs require exactly one Dataset or time-series reference', path: ['data']});
    }
    if (hasDataset && chartSpec.data.series_id != null) {
      context.addIssue({code: 'custom', message: 'pie Dataset chart specs must not reference a primary series', path: ['data', 'series_id']});
    }
    if (chartSpec.category_field == null || chartSpec.x_field !== chartSpec.category_field || chartSpec.y_fields.length !== 1) {
      context.addIssue({code: 'custom', message: 'pie chart fields require one category and one measure', path: ['x_field']});
    }
    if (chartSpec.category_field === chartSpec.y_fields[0]) {
      context.addIssue({code: 'custom', message: 'pie category_field and measure field must differ', path: ['category_field']});
    }
    if (chartSpec.bar_data.length > 0) {
      context.addIssue({code: 'custom', message: 'pie chart specs must not include bar_data', path: ['bar_data']});
    }
    if (chartSpec.slice_data.length < 2 || chartSpec.slice_data.length > 8) {
      context.addIssue({code: 'custom', message: 'pie chart specs require between 2 and 8 slices', path: ['slice_data']});
    }
    const categories = chartSpec.slice_data.map((datum) => datum.category);
    if (new Set(categories).size !== categories.length) {
      context.addIssue({code: 'custom', message: 'pie chart categories must be unique', path: ['slice_data']});
    }
    if (chartSpec.slice_data.reduce((total, datum) => total + datum.value, 0) <= 0) {
      context.addIssue({code: 'custom', message: 'pie chart values must have a positive total', path: ['slice_data']});
    }
    if (chartSpec.sort !== 'none' || chartSpec.top_n != null) {
      context.addIssue({code: 'custom', message: 'pie chart specs do not support sorting or top_n', path: ['sort']});
    }
    if (chartSpec.timeframe != null) {
      context.addIssue({code: 'custom', message: 'pie chart specs must not include timeframe', path: ['timeframe']});
    }
  }
  if (chartSpec.chart_type !== 'line') {
    if (chartSpec.category_timeline.length === 0) {
      if (chartSpec.category_timeline_alignment != null) {
        context.addIssue({code: 'custom', message: 'category_timeline_alignment requires category_timeline', path: ['category_timeline_alignment']});
      }
      if (chartSpec.data.series_ids.length > 0) {
        context.addIssue({code: 'custom', message: 'series-backed category chart specs require category_timeline', path: ['category_timeline']});
      }
    } else {
      if (chartSpec.category_timeline_alignment !== 'union-carry-forward') {
        context.addIssue({code: 'custom', message: 'category_timeline requires union-carry-forward alignment', path: ['category_timeline_alignment']});
      }
      const timestamps = chartSpec.category_timeline.map((frame) => Date.parse(frame.timestamp));
      if (timestamps.some((timestamp, index) => index > 0 && timestamp <= timestamps[index - 1]!)) {
        context.addIssue({code: 'custom', message: 'category timeline timestamps must be strictly increasing', path: ['category_timeline']});
      }
      const staticData = chartSpec.chart_type === 'vertical_bar' || chartSpec.chart_type === 'horizontal_bar'
        ? chartSpec.bar_data
        : chartSpec.slice_data;
      const categories = staticData.map((datum) => datum.category);
      chartSpec.category_timeline.forEach((frame, index) => {
        if (frame.values.map((value) => value.category).join('\u0000') !== categories.join('\u0000')) {
          context.addIssue({code: 'custom', message: 'category timeline frames must use the prepared category order', path: ['category_timeline', index, 'values']});
        }
        if ((chartSpec.chart_type === 'pie' || chartSpec.chart_type === 'donut') && frame.values.some((value) => value.value < 0)) {
          context.addIssue({code: 'custom', message: 'pie category timeline values must be non-negative', path: ['category_timeline', index, 'values']});
        }
        if ((chartSpec.chart_type === 'pie' || chartSpec.chart_type === 'donut') && frame.values.reduce((total, value) => total + value.value, 0) <= 0) {
          context.addIssue({code: 'custom', message: 'pie category timeline values must have a positive total', path: ['category_timeline', index, 'values']});
        }
        if (chartSpec.unit === 'probability' && frame.values.some((value) => value.value < 0 || value.value > 1)) {
          context.addIssue({code: 'custom', message: 'probability category timeline values must be between 0 and 1', path: ['category_timeline', index, 'values']});
        }
      });
      const finalValues = chartSpec.category_timeline[chartSpec.category_timeline.length - 1]!.values;
      if (finalValues.some((value, index) => !nearlyEqual(value.value, staticData[index]!.value))) {
        context.addIssue({code: 'custom', message: 'category chart data must match the final category timeline frame', path: ['category_timeline']});
      }
    }
  }
  if (chartSpec.x_field === chartSpec.y_fields[0]) {
    context.addIssue({
      code: 'custom',
      message: 'x_field must not also be a y_field',
      path: ['x_field'],
    });
  }
  const movementIds = new Set(chartSpec.movement_ids);
  if (movementIds.size !== chartSpec.movement_ids.length) {
    context.addIssue({
      code: 'custom',
      message: 'movement_ids must be unique',
      path: ['movement_ids'],
    });
  }
  chartSpec.annotations.forEach((annotation, index) => {
    if (annotation.movement_id != null && !movementIds.has(annotation.movement_id)) {
      context.addIssue({
        code: 'custom',
        message: 'annotations must reference movement_ids',
        path: ['annotations', index, 'movement_id'],
      });
    }
  });
});

const nearlyEqual = (first: number, second: number): boolean => {
  return Math.abs(first - second) <= Math.max(Math.abs(first), Math.abs(second)) * 1e-9 + 1e-12;
};

export const VideoInputSchema = z.object({
  schema: z.literal('datareel.video-input').default('datareel.video-input'),
  schema_version: z.enum(['1.0', '2.0']).default('1.0'),
  title: nonEmptyString,
  label: nonEmptyString,
  unit: SeriesUnitSchema,
  unit_metadata: UnitMetadataSchema,
  formatting: SeriesFormattingSchema.default({
    minimum_fraction_digits: 0,
    maximum_fraction_digits: 2,
    use_grouping: true,
  }),
  chart_spec: ChartSpecSchema.nullable().default(null),
  category_series_ids: z.record(nonEmptyString, nonEmptyString).default({}),
  series: z.array(TimeSeriesSchema).default([]),
  points: z.array(PricePointSchema).default([]),
  highlight: HighlightSchema.nullable().default(null),
  movements: z.array(MovementSchema).default([]),
  primary_movement_id: nonEmptyString.nullable().optional(),
  visible_movement_ids: z.array(nonEmptyString).nullable().optional(),
  highlight_timeline: z.array(HighlightTimelineEntrySchema).default([]),
  highlight_overlays: z.array(HighlightOverlaySchema).default([]),
  story_annotations: z.array(StoryAnnotationSchema).default([]),
  data_timeline_seconds: finiteNumber.positive().nullable().default(null),
  design_profile: DesignProfileSchema,
  source_attribution: nonEmptyString.nullable().default(null),
  visual_spec: ResolvedChartVisualSpecSchema.nullable().optional(),
  background_image_data_url: z.string().startsWith('data:image/').nullable().optional(),
  width: z.number().int().positive(),
  height: z.number().int().positive(),
  fps: z.number().int().positive(),
  duration_seconds: z.number().min(1).max(600),
}).superRefine((input, context) => {
  if (input.unit === 'custom' && input.unit_metadata.custom_label == null) {
    context.addIssue({
      code: 'custom',
      message: 'custom requires unit_metadata.custom_label',
      path: ['unit_metadata', 'custom_label'],
    });
  }
  const movementIds = new Set(input.movements.map((movement) => movement.id));
  if (movementIds.size !== input.movements.length) {
    context.addIssue({
      code: 'custom',
      message: 'movement IDs must be unique',
      path: ['movements'],
    });
  }
  if (input.movements.length > 0 && input.primary_movement_id == null) {
    context.addIssue({
      code: 'custom',
      message: 'primary_movement_id is required when movements are present',
      path: ['primary_movement_id'],
    });
  }
  if (input.primary_movement_id != null && !movementIds.has(input.primary_movement_id)) {
    context.addIssue({
      code: 'custom',
      message: 'must reference a movement',
      path: ['primary_movement_id'],
    });
  }
  if (input.visible_movement_ids != null) {
    const visibleIds = new Set(input.visible_movement_ids);
    if (visibleIds.size !== input.visible_movement_ids.length) {
      context.addIssue({
        code: 'custom',
        message: 'must not contain duplicates',
        path: ['visible_movement_ids'],
      });
    }
    input.visible_movement_ids.forEach((movementId, index) => {
      if (!movementIds.has(movementId)) {
        context.addIssue({
          code: 'custom',
          message: 'must reference a movement',
          path: ['visible_movement_ids', index],
        });
      }
    });
  }
  const storyIds = new Set(input.story_annotations.map((annotation) => annotation.id));
  if (input.schema_version !== '2.0' && input.story_annotations.some((item) => item.source_type === 'manual')) {
    context.addIssue({code: 'custom', message: 'manual story annotations require version 2.0', path: ['schema_version']});
  }
  const validStoryIds = new Set([...movementIds, ...storyIds]);
  if (storyIds.size !== input.story_annotations.length) {
    context.addIssue({code: 'custom', message: 'story annotation IDs must be unique', path: ['story_annotations']});
  }
  const overlayIds = new Set(input.highlight_overlays.map((overlay) => overlay.highlight_id));
  if (overlayIds.size !== input.highlight_overlays.length) {
    context.addIssue({code: 'custom', message: 'must contain unique story IDs', path: ['highlight_overlays']});
  }
  input.highlight_overlays.forEach((overlay, index) => {
    if (!validStoryIds.has(overlay.highlight_id)) {
      context.addIssue({code: 'custom', message: 'must reference a story annotation', path: ['highlight_overlays', index, 'highlight_id']});
    }
  });
  const scheduledIds = new Set<string>();
  input.highlight_timeline.forEach((entry, index) => {
    if (!validStoryIds.has(entry.highlight_id)) {
      context.addIssue({
        code: 'custom',
        message: 'must reference a story annotation',
        path: ['highlight_timeline', index, 'highlight_id'],
      });
    }
    if (scheduledIds.has(entry.highlight_id)) {
      context.addIssue({
        code: 'custom',
        message: 'each movement may be scheduled only once',
        path: ['highlight_timeline', index, 'highlight_id'],
      });
    }
    scheduledIds.add(entry.highlight_id);
    if (entry.end_seconds > input.duration_seconds) {
      context.addIssue({
        code: 'custom',
        message: 'must fit inside duration_seconds',
        path: ['highlight_timeline', index, 'end_seconds'],
      });
    }
    const previous = input.highlight_timeline[index - 1];
    if (previous != null && entry.start_seconds < previous.end_seconds) {
      context.addIssue({
        code: 'custom',
        message: 'highlight timeline intervals must not overlap',
        path: ['highlight_timeline', index, 'start_seconds'],
      });
    }
  });
  const isLineChart = input.chart_spec == null || input.chart_spec.chart_type === 'line';
  if (isLineChart && input.points.length === 0) {
    context.addIssue({code: 'custom', message: 'line video inputs require at least one point', path: ['points']});
  }
  if (!isLineChart && input.series.length > 0) {
    context.addIssue({code: 'custom', message: 'category chart video inputs must not include time series', path: ['series']});
  }
  if (input.chart_spec != null) {
    if (Object.keys(input.category_series_ids).length > 0) {
      if (input.chart_spec.chart_type === 'line') {
        context.addIssue({
          code: 'custom',
          message: 'line video inputs must not map categories to series',
          path: ['category_series_ids'],
        });
      } else {
        const categories = input.chart_spec.category_timeline.length > 0
          ? input.chart_spec.category_timeline[0]!.values.map((item) => item.category)
          : input.chart_spec.chart_type === 'vertical_bar' || input.chart_spec.chart_type === 'horizontal_bar'
            ? input.chart_spec.bar_data.map((item) => item.category)
            : input.chart_spec.slice_data.map((item) => item.category);
        const mappedCategories = Object.keys(input.category_series_ids);
        const mappedSeriesIds = Object.values(input.category_series_ids);
        if (
          mappedCategories.length !== categories.length
          || mappedCategories.some((category) => !categories.includes(category))
        ) {
          context.addIssue({
            code: 'custom',
            message: 'category_series_ids must map every chart category',
            path: ['category_series_ids'],
          });
        }
        if (
          mappedSeriesIds.length !== input.chart_spec.data.series_ids.length
          || mappedSeriesIds.some((seriesId) => !input.chart_spec!.data.series_ids.includes(seriesId))
        ) {
          context.addIssue({
            code: 'custom',
            message: 'category_series_ids must reference chart series',
            path: ['category_series_ids'],
          });
        }
      }
    }
    if (input.chart_spec.chart_type === 'line' && input.series.length > 0) {
      const suppliedSeriesIds = new Set(input.series.map((series) => series.source));
      if (suppliedSeriesIds.size !== input.series.length) {
        context.addIssue({code: 'custom', message: 'series sources must be unique', path: ['series']});
      }
      input.chart_spec.data.series_ids.forEach((seriesId, index) => {
        if (!suppliedSeriesIds.has(seriesId)) {
          context.addIssue({
            code: 'custom',
            message: 'chart_spec series_ids must reference series',
            path: ['chart_spec', 'data', 'series_ids', index],
          });
        }
      });
      input.series.forEach((series, index) => {
        if (series.unit !== input.chart_spec!.unit) {
          context.addIssue({code: 'custom', message: 'series unit must match chart_spec unit', path: ['series', index, 'unit']});
        }
      });
    }
    if (input.chart_spec.unit !== input.unit) {
      context.addIssue({
        code: 'custom',
        message: 'chart_spec unit must match the video input unit',
        path: ['chart_spec', 'unit'],
      });
    }
    if (JSON.stringify(input.chart_spec.unit_metadata) !== JSON.stringify(input.unit_metadata)) {
      context.addIssue({
        code: 'custom',
        message: 'chart_spec unit_metadata must match the video input',
        path: ['chart_spec', 'unit_metadata'],
      });
    }
    if (JSON.stringify(input.chart_spec.formatting) !== JSON.stringify(input.formatting)) {
      context.addIssue({
        code: 'custom',
        message: 'chart_spec formatting must match the video input',
        path: ['chart_spec', 'formatting'],
      });
    }
    input.chart_spec.movement_ids.forEach((movementId, index) => {
      if (!movementIds.has(movementId)) {
        context.addIssue({
          code: 'custom',
          message: 'chart_spec movement_ids must reference movements',
          path: ['chart_spec', 'movement_ids', index],
        });
      }
    });
  }
  if (input.unit !== 'probability') {
    return;
  }

  input.points.forEach((point, index) => {
    if (point.value < 0 || point.value > 1) {
      context.addIssue({
        code: 'custom',
        message: 'must be between 0 and 1 for probability series',
        path: ['points', index, 'value'],
      });
    }
  });
  if (input.highlight != null) {
    for (const field of ['start_value', 'end_value'] as const) {
      if (input.highlight[field] < 0 || input.highlight[field] > 1) {
        context.addIssue({
          code: 'custom',
          message: 'must be between 0 and 1 for probability series',
          path: ['highlight', field],
        });
      }
    }
  }
  input.movements.forEach((movement, index) => {
    for (const field of ['start_value', 'end_value'] as const) {
      if (movement[field] < 0 || movement[field] > 1) {
        context.addIssue({
          code: 'custom',
          message: 'must be between 0 and 1 for probability series',
          path: ['movements', index, field],
        });
      }
    }
  });
});

export type TimeSeriesPoint = z.infer<typeof PricePointSchema>;
export type PricePoint = TimeSeriesPoint;
export type TimeSeries = z.infer<typeof TimeSeriesSchema>;
export type Highlight = z.infer<typeof HighlightSchema>;
export type Movement = z.infer<typeof MovementSchema>;
export type BarDatum = z.infer<typeof BarDatumSchema>;
export type SliceDatum = z.infer<typeof SliceDatumSchema>;
export type CategoryTimelineFrame = z.infer<typeof CategoryTimelineFrameSchema>;
export type ResolvedChartVisualSpec = z.infer<typeof ResolvedChartVisualSpecSchema>;
export type HighlightTimelineEntry = z.infer<typeof HighlightTimelineEntrySchema>;
export type HighlightOverlay = z.infer<typeof HighlightOverlaySchema>;
export type StoryAnnotation = z.infer<typeof StoryAnnotationSchema>;
export type DesignProfile = z.infer<typeof DesignProfileSchema>;
export type ChartSpec = z.infer<typeof ChartSpecSchema>;
export type VideoInput = z.infer<typeof VideoInputSchema>;

export const formatVideoInputValidationError = (error: z.ZodError): string => {
  const issues = error.issues.map((issue) => {
    const path = issue.path.length === 0 ? 'input' : issue.path.join('.');
    return `- ${path}: ${issue.message}`;
  });

  return `Invalid video input:\n${issues.join('\n')}`;
};

// Never log record keys (such as series IDs), issue messages, or input values.
const diagnosticFields = new Set((
  'schema schema_version title label unit unit_metadata formatting chart_spec design_profile '
  + 'visual_spec points series movements highlight highlight_timeline highlight_overlays '
  + 'story_annotations category_series_ids primary_movement_id visible_movement_ids '
  + 'width height fps duration_seconds data_timeline_seconds background_image_data_url '
  + 'source_attribution time_axis source display canvas axes x_domain y_domain x_ticks y_ticks '
  + 'layout plot_box legend_box title_box current_date_box source_box story_text_box '
  + 'x_axis_title_box y_axis_title_box typography labels series_icons_png background_image_png '
  + 'background_gradient line_labels category_order final_timestamp text_metrics '
  + 'x y color value timestamp anchor_x anchor_y position start_timestamp end_timestamp '
  + 'start_seconds end_seconds fade_in_seconds fade_out_seconds headline annotation text '
  + 'display_start_timestamp display_end_timestamp related_series_ids highlight_id '
  + 'data series_ids series_id category_timeline start_value end_value duration change '
  + 'absolute_change relative_change score_components direction movement_type '
  + 'chart_title line_label_size line_thickness line_label_color axis_label_color '
  + 'title_color title_size title_stroke_color title_stroke_size highlight_visuals icon_size '
  + 'series_styles upward_scale minimum padding formatted_value'
).split(' '));
const diagnosticRecords = new Set(['series_icons_png', 'series_styles', 'text_metrics', 'category_series_ids', 'score_components']);

export const safeVideoInputIssues = (error: z.ZodError): string[] => [
  ...new Set(error.issues.map(({path, code}) => {
    const parts: string[] = [];
    for (const part of path.slice(0, 8)) {
      if (typeof part === 'number') parts.push('item');
      else if (typeof part === 'string' && diagnosticFields.has(part)) parts.push(part);
      else {
        parts.push('field');
        break;
      }
      if (typeof part === 'string' && diagnosticRecords.has(part)) break;
    }
    return `${parts.join('.') || 'input'}:${code}`;
  })),
].slice(0, 4);

export const parseVideoInput = (input: unknown): VideoInput => {
  const result = VideoInputSchema.safeParse(input);

  if (!result.success) {
    throw new Error(formatVideoInputValidationError(result.error), {cause: result.error});
  }

  return result.data;
};
