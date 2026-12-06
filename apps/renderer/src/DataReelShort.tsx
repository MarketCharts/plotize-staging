import {useMemo, useState, useEffect, type CSSProperties, type FC} from 'react';
import {AbsoluteFill, Img, useCurrentFrame, delayRender, continueRender, cancelRender} from 'remotion';
import {
  getNiceTicks,
  createUpwardAxisEvaluator,
  createBarValueAxisEvaluator,
  isDynamicValueAxisEnabled,
  getTicksWithinDomain,
  getInitialFollowWindow,
  getPointsThroughTime,
  getRevealingVisibleDomain,
  getTimeDomain,
  getValueDomain,
  mapTimestampToX as mapCoordinateToX,
  mapValueToY,
  pointsToSvgPath,
} from './chart-coordinates';
import {
  getCategoryFocus,
  getHorizontalBarValueLabelPlacement,
  getScheduledHighlightState,
  getScheduledHighlightStates,
  getScheduledStoryState,
} from './category-highlights';
import {layoutPieLabels, wrapPresentationLabel} from './category-label-layout';
import {layoutHighlightLabels, resolveHighlightTextWrap, resolveHighlightZoneEnvelope, wrapHighlightText} from './highlight-layout';
import {createTemporalChartStateEvaluator, getBarPresentationValues, getBarSlotPosition, selectTopRankedValues} from './temporal-chart-state';
import {getCanonicalTemporalPosition, getDataTimelineFrameCount, getLineRevealFrameCount, toDisplayTime} from './temporal-progress';
import {positionEndpointLabels} from './endpoint-labels';
import {wrapChartTitle} from './title-layout';
import {createRevealingTickPlans, createTimeTickPlan, filterRevealedTicks, formatCurrentTemporalTime, getRevealingTickPlan, getTemporalGranularity} from './time-ticks';
import {
  parseVideoInput,
  type Movement,
  type TimeSeries,
  type VideoInput,
} from './video-input';
import {formatValue, resolveStableDecimalPlaces} from './value-formatting';
import {
  getResolvedCanvasSize,
  getResolvedCurrentDate,
  getResolvedPlotBounds,
  getResolvedSeriesColor,
} from './visual-spec';

const page: CSSProperties = {
  backgroundColor: '#f7f4ed',
  color: '#14213d',
  display: 'flex',
  fontFamily:
    'Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
  padding: '112px 72px 96px',
};

const content: CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  gap: 36,
  height: '100%',
  position: 'relative',
  width: '100%',
};

const title: CSSProperties = {
  fontSize: 76,
  fontWeight: 800,
  letterSpacing: 0,
  lineHeight: 1.08,
  margin: 0,
  overflowWrap: 'anywhere',
  textAlign: 'center',
};

const chartArea: CSSProperties = {
  backgroundColor: '#ffffff',
  display: 'flex',
  padding: '28px 20px 8px',
  width: '100%',
};

const chart: CSSProperties = {
  display: 'block',
  height: 'auto',
  width: '100%',
};

const endpointLabelGap = 16;

const getPageStyle = (videoInput: VideoInput): CSSProperties => ({
  ...page,
  backgroundColor: videoInput.design_profile.transparent_background ? 'transparent' : videoInput.design_profile.background,
  color: videoInput.design_profile.foreground,
  fontFamily: `${videoInput.visual_spec?.typography.font_family ?? videoInput.design_profile.font_family}, ui-sans-serif, system-ui, sans-serif`,
  fontWeight: videoInput.visual_spec?.typography.text_weight ?? videoInput.design_profile.text_weight,
  padding: videoInput.visual_spec != null ? 0 : videoInput.design_profile.spacing === 'compact'
    ? '88px 64px 80px'
    : videoInput.design_profile.spacing === 'generous'
      ? '132px 80px 112px'
      : page.padding,
});

const ChartBackground: FC<{videoInput: VideoInput}> = ({videoInput}) => {
  const gradient = videoInput.visual_spec?.background_gradient;
  const image = videoInput.visual_spec?.background_image_png;
  if ((gradient == null && !image) || videoInput.design_profile.transparent_background) return null;
  const id = 'plotize-chart-background';
  const stops = gradient?.stops.map(({color, position}) => (
    <stop key={position} offset={position} stopColor={color} />
  ));
  return <>
    {gradient && <svg aria-hidden="true" width="100%" height="100%" style={{position: 'absolute', inset: 0, pointerEvents: 'none'}}>
    <defs>
      {gradient.kind === 'linear'
        ? <linearGradient id={id} gradientUnits="userSpaceOnUse" x1={gradient.x1} y1={gradient.y1}
            x2={gradient.x2} y2={gradient.y2}>{stops}</linearGradient>
        : <radialGradient id={id} gradientUnits="userSpaceOnUse" cx={gradient.x1} cy={gradient.y1}
            r={gradient.radius}>{stops}</radialGradient>}
    </defs>
    <rect width="100%" height="100%" fill={`url(#${id})`} />
    </svg>}
    {image && <Img alt="" style={{position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none'}}
      src={`data:image/png;base64,${image}`} />}
  </>;
};

const getTitleStyle = (videoInput: VideoInput): CSSProperties => ({
  ...title,
  fontSize: videoInput.visual_spec?.typography.title_size ?? title.fontSize,
  fontFamily: `${videoInput.visual_spec?.typography.font_family ?? videoInput.design_profile.font_family}, ui-sans-serif, system-ui, sans-serif`,
  fontWeight: videoInput.visual_spec?.typography.title_weight ?? title.fontWeight,
  color: videoInput.visual_spec?.typography.title_color ?? videoInput.design_profile.title_color ?? videoInput.design_profile.foreground,
  WebkitTextStroke: `${videoInput.visual_spec?.typography.title_stroke_size ?? videoInput.design_profile.title_stroke_size}px ${videoInput.visual_spec?.typography.title_stroke_color ?? videoInput.design_profile.title_stroke_color ?? videoInput.design_profile.background}`,
  ...(videoInput.visual_spec == null ? {} : {
    left: `${videoInput.visual_spec.layout.title_box.x * 100}%`,
    maxHeight: `${videoInput.visual_spec.layout.title_box.height * 100}%`,
    position: 'absolute',
    top: `${videoInput.visual_spec.layout.title_box.y * 100}%`,
    width: `${videoInput.visual_spec.layout.title_box.width * 100}%`,
  }),
});

const getChartAreaStyle = (videoInput: VideoInput): CSSProperties => ({
  ...chartArea,
  backgroundColor: videoInput.visual_spec == null ? videoInput.design_profile.background : 'transparent',
  ...(videoInput.visual_spec == null ? {} : {
    height: '100%',
    inset: 0,
    padding: 0,
    position: 'absolute',
    width: '100%',
  }),
});

const getChartStyle = (videoInput: VideoInput): CSSProperties => ({
  ...chart,
  ...(videoInput.visual_spec == null ? {} : {height: '100%', width: '100%'}),
});

const getChartViewBox = (videoInput: VideoInput): string => {
  const canvas = getResolvedCanvasSize(videoInput);
  return `0 0 ${canvas.width} ${canvas.height}`;
};

const ChartFontAssets: FC<{videoInput: VideoInput}> = ({videoInput}) => {
  const css = videoInput.visual_spec?.typography.font_css ?? '';
  const family = videoInput.visual_spec?.typography.font_family ?? '';
  const [handle] = useState(() => css ? delayRender('Loading chart font') : null);
  useEffect(() => {
    if (handle == null) return;
    Promise.all([document.fonts.load(`400 16px "${family}"`), document.fonts.load(`700 16px "${family}"`)])
      .then(() => continueRender(handle)).catch(cancelRender);
  }, [family, handle]);
  return css ? <style>{css}</style> : null;
};

const getTextWeight = (videoInput: VideoInput): number => (
  videoInput.visual_spec?.typography.text_weight ?? videoInput.design_profile.text_weight
);

const getVisualBox = (
  videoInput: VideoInput,
  name: 'story_text_box' | 'current_date_box' | 'legend_box' | 'x_axis_title_box' | 'y_axis_title_box',
): {height: number; width: number; x: number; y: number} | null => {
  const visual = videoInput.visual_spec;
  if (visual == null) return null;
  const canvas = getResolvedCanvasSize(videoInput);
  const box = visual.layout[name];
  if (box == null) return null;
  return {height: box.height * canvas.height, width: box.width * canvas.width, x: box.x * canvas.width, y: box.y * canvas.height};
};

type DisplayMovement = Pick<
  Movement,
  'id' | 'start_timestamp' | 'end_timestamp' | 'start_value' | 'end_value' | 'change'
> & {duration?: string};

const legacyHighlightMovement = (videoInput: VideoInput): DisplayMovement | null => {
  if (videoInput.highlight == null) return null;
  return {
  id: 'legacy-highlight',
  start_timestamp: videoInput.highlight.start_timestamp,
  end_timestamp: videoInput.highlight.end_timestamp,
  start_value: videoInput.highlight.start_value,
  end_value: videoInput.highlight.end_value,
  change: videoInput.highlight.change,
  };
};

const getPrimaryMovement = (videoInput: VideoInput): DisplayMovement | null => {
  if (videoInput.primary_movement_id != null) {
    return videoInput.movements.find(
      (movement) => movement.id === videoInput.primary_movement_id,
    ) ?? null;
  }

  return legacyHighlightMovement(videoInput);
};

const clamp = (value: number, minimum: number, maximum: number): number => {
  return Math.min(Math.max(value, minimum), maximum);
};

const formatTimestamp = (timestamp: string, rangeMilliseconds = 0): string => {
  const options: Intl.DateTimeFormatOptions = rangeMilliseconds <= 2 * 24 * 60 * 60 * 1000
    ? {day: 'numeric', hour: 'numeric', minute: '2-digit', month: 'short'}
    : rangeMilliseconds <= 90 * 24 * 60 * 60 * 1000
      ? {day: 'numeric', month: 'short'}
      : rangeMilliseconds <= 2 * 365 * 24 * 60 * 60 * 1000
        ? {month: 'short', year: 'numeric'}
        : {year: 'numeric'};
  return new Intl.DateTimeFormat('en-US', {...options, timeZone: 'UTC'}).format(new Date(timestamp));
};

const getTimestampRange = (timestamps: readonly string[]): number => {
  if (timestamps.length < 2) return 0;
  return Math.max(0, Date.parse(timestamps.at(-1)!) - Date.parse(timestamps[0]!));
};

const getCategoryValueDomain = (
  timeline: NonNullable<VideoInput['chart_spec']>['category_timeline'],
  fallback: readonly {value: number}[],
): {maximum: number; minimum: number} => {
  let minimum = 0;
  let maximum = 0;
  const collect = (values: readonly {value: number}[]) => {
    for (const item of values) {
      if (!Number.isFinite(item.value)) continue;
      minimum = Math.min(minimum, item.value);
      maximum = Math.max(maximum, item.value);
    }
  };
  if (timeline.length === 0) collect(fallback);
  else timeline.forEach((entry) => collect(entry.values));
  return {maximum, minimum};
};

const pieColors = ['#075b63', '#e55d3a', '#1f7a8c', '#7d5ba6', '#d59f1a', '#b44227', '#4b7f52', '#7d8ca3'];
const getCategorySeriesId = (videoInput: VideoInput, category: string | undefined): string | undefined => {
  return category == null ? undefined : videoInput.category_series_ids[category];
};

const getCategoryLabel = (videoInput: VideoInput, category: string): string => {
  const seriesId = getCategorySeriesId(videoInput, category);
  return videoInput.visual_spec?.series.find((series) => series.id === category)?.label
    ?? (seriesId == null ? null : videoInput.design_profile.series_styles[seriesId]?.display_name) ?? category;
};

const getSeriesColor = (videoInput: VideoInput, index: number, seriesId?: string, category?: string): string => {
  const categoryIndex = category == null ? index : (videoInput.chart_spec?.bar_data.length
    ? videoInput.chart_spec.bar_data : videoInput.chart_spec?.slice_data ?? []).findIndex((datum) => datum.category === category);
  const stableIndex = categoryIndex < 0 ? index : categoryIndex;
  const identifier = seriesId
    ?? getCategorySeriesId(videoInput, category)
    ?? videoInput.chart_spec?.data.series_ids[index]
    ?? category;
  return getResolvedSeriesColor(
    videoInput.visual_spec,
    category ?? identifier,
    (identifier == null ? null : videoInput.design_profile.series_styles[identifier]?.color)
    ?? pieColors[stableIndex % pieColors.length]
    ?? '#075b63',
  );
};

const getHighlightOverlay = (videoInput: VideoInput, movementId: string | undefined) => {
  return movementId == null
    ? null
    : videoInput.highlight_overlays.find((overlay) => overlay.highlight_id === movementId) ?? null;
};

const directLabelLines = (text: string, maximumCharacters: number): string[] => {
  return wrapPresentationLabel(text, maximumCharacters);
};

const HighlightStoryText: FC<{
  fontSize?: number;
  opacity: number;
  text: string | null | undefined;
  videoInput: VideoInput;
  x?: number;
  y: number;
  maximumCharacters?: number;
  lines?: string[];
}> = ({fontSize = 22, opacity, text, videoInput, x = 470, y, maximumCharacters = 46, lines}) => {
  if (text == null || opacity <= 0) return null;
  const resolvedLines = lines ?? wrapHighlightText(text, maximumCharacters);
  const lineHeight = fontSize * 1.22;
  const firstBaseline = y - ((resolvedLines.length - 1) * lineHeight) / 2;
  return (
    <g opacity={opacity}>
      {resolvedLines.map((line, index) => (
        <text
          fill={videoInput.design_profile.highlight_visuals.text_color ?? videoInput.design_profile.foreground}
          fontSize={fontSize}
          dominantBaseline="middle"
          fontWeight={getTextWeight(videoInput)}
          key={`${line}-${index}`}
          textAnchor="middle"
          x={x}
          y={firstBaseline + index * lineHeight}
        >
          {line}
        </text>
      ))}
    </g>
  );
};

const LayoutDiagnostics: FC<{videoInput: VideoInput}> = ({videoInput}) => {
  const visual = videoInput.visual_spec;
  if (visual == null || !visual.debug) return null;
  const canvas = getResolvedCanvasSize(videoInput);
  return (
    <g fill="none" pointerEvents="none" stroke="#d13c7b" strokeDasharray="8 6" strokeWidth={1.5}>
      {Object.entries(visual.layout).map(([name, box]) => (
        <g key={name}>
          <rect height={box.height * canvas.height} width={box.width * canvas.width} x={box.x * canvas.width} y={box.y * canvas.height} />
          <text fill="#d13c7b" fontSize={14} stroke="none" x={box.x * canvas.width} y={box.y * canvas.height - 5}>{name}</text>
        </g>
      ))}
      {visual.pie == null ? null : <circle cx={visual.pie.center_x * canvas.width} cy={visual.pie.center_y * canvas.height} r={visual.pie.outer_radius * canvas.width} />}
    </g>
  );
};

const ResolvedTitle: FC<{videoInput: VideoInput}> = ({videoInput}) => {
  const visual = videoInput.visual_spec;
  if (visual == null || !videoInput.design_profile.show_chart_title) return null;
  const canvas = getResolvedCanvasSize(videoInput);
  const box = visual.layout.title_box;
  const lines = visual.title?.lines ?? wrapChartTitle(videoInput.title);
  const lineHeight = visual.title?.line_height ?? visual.typography.title_size * visual.typography.title_line_height;
  const firstBaseline = visual.title?.first_baseline ?? (box.y + box.height / 2) * canvas.height - ((lines.length - 1) * lineHeight) / 2 + visual.typography.title_size * 0.36;
  const titleX = (box.x + box.width / 2) * canvas.width;
  return (
    <g>
      <text
        fill={visual.typography.title_color}
        fontFamily={visual.typography.font_family}
        fontSize={visual.typography.title_size}
        fontWeight={visual.typography.title_weight}
        letterSpacing={0}
        paintOrder="stroke fill"
        stroke={visual.typography.title_stroke_color}
        strokeWidth={visual.typography.title_stroke_size}
        textAnchor="middle"
        x={titleX}
        y={firstBaseline}
      >
        {lines.map((line, index) => <tspan dy={index === 0 ? 0 : lineHeight} key={`${line}-${index}`} x={titleX}>{line}</tspan>)}
      </text>
    </g>
  );
};

const piePoint = (centerX: number, centerY: number, radius: number, angle: number) => ({
  x: centerX + radius * Math.cos((angle * Math.PI) / 180),
  y: centerY + radius * Math.sin((angle * Math.PI) / 180),
});

const pieSegmentPath = (
  centerX: number,
  centerY: number,
  radius: number,
  startAngle: number,
  endAngle: number,
  innerRadius: number,
): string => {
  const outerStart = piePoint(centerX, centerY, radius, startAngle);
  const outerEnd = piePoint(centerX, centerY, radius, endAngle);
  const largeArc = endAngle - startAngle > 180 ? 1 : 0;
  if (innerRadius === 0) {
    return `M ${centerX} ${centerY} L ${outerStart.x} ${outerStart.y} A ${radius} ${radius} 0 ${largeArc} 1 ${outerEnd.x} ${outerEnd.y} Z`;
  }
  const innerEnd = piePoint(centerX, centerY, innerRadius, endAngle);
  const innerStart = piePoint(centerX, centerY, innerRadius, startAngle);
  return `M ${outerStart.x} ${outerStart.y} A ${radius} ${radius} 0 ${largeArc} 1 ${outerEnd.x} ${outerEnd.y} L ${innerEnd.x} ${innerEnd.y} A ${innerRadius} ${innerRadius} 0 ${largeArc} 0 ${innerStart.x} ${innerStart.y} Z`;
};

const DataReelPie: FC<{videoInput: VideoInput}> = ({videoInput}) => {
  const frame = useCurrentFrame();
  const canvas = getResolvedCanvasSize(videoInput);
  const chartSpec = videoInput.chart_spec!;
  const dataTimelineFrames = getDataTimelineFrameCount(videoInput.fps, videoInput.duration_seconds, videoInput.data_timeline_seconds);
  const temporalState = useMemo(
    () => createTemporalChartStateEvaluator(chartSpec.category_timeline, videoInput.fps, dataTimelineFrames, videoInput.visual_spec?.time_axis),
    [chartSpec.category_timeline, dataTimelineFrames, videoInput.fps, videoInput.visual_spec?.time_axis],
  ).evaluate(frame);
  const currentTimestamp = temporalState.timestamp;
  const slices = temporalState.values.length > 0 ? temporalState.values : chartSpec.slice_data;
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);
  const safeTotal = Number.isFinite(total) && total > 0 ? total : 1;
  const temporalGranularity = getTemporalGranularity({
    start: Date.parse(chartSpec.category_timeline[0]?.timestamp ?? videoInput.points[0]?.timestamp ?? '1970-01-01T00:00:00Z'),
    end: Date.parse(chartSpec.category_timeline.at(-1)?.timestamp ?? videoInput.points.at(-1)?.timestamp ?? '1970-01-01T00:00:00Z'),
  });
  const resolvedPie = videoInput.visual_spec?.pie;
  const centerX = resolvedPie?.center_x != null ? resolvedPie.center_x * canvas.width : 470;
  const centerY = resolvedPie?.center_y != null ? resolvedPie.center_y * canvas.height : 280;
  const maximumRadius = resolvedPie?.outer_radius != null ? resolvedPie.outer_radius * canvas.width : 205;
  const categoryMovement = videoInput.primary_movement_id == null
    ? null
    : videoInput.movements.find((movement) => movement.id === videoInput.primary_movement_id) ?? null;
  const scheduledHighlight = getScheduledHighlightState(
    frame,
    videoInput.fps,
    videoInput.highlight_timeline,
    videoInput.movements,
  );
  const scheduledStory = getScheduledStoryState(
    frame,
    videoInput.fps,
    videoInput.highlight_timeline,
    videoInput.story_annotations,
  );
  const activeCategoryMovement = videoInput.highlight_timeline.length > 0
    ? scheduledHighlight?.movement ?? null
    : categoryMovement;
  const activeCategoryTarget = scheduledStory == null
    ? activeCategoryMovement
    : {series_id: scheduledStory.annotation.related_series_ids[0] ?? null};
  const categoryHighlight = getCategoryFocus(
    videoInput.category_series_ids,
    slices,
    activeCategoryTarget,
  );
  const highlightOpacity = videoInput.design_profile.highlight_visuals.enabled
    ? (scheduledStory?.opacity ?? scheduledHighlight?.opacity ?? (categoryHighlight == null ? 0 : 1))
    : 0;
  let cursor = resolvedPie?.start_angle ?? -90;
  const pieSlices = slices.map((slice, index) => {
    const startAngle = cursor;
    const endAngle = cursor + (slice.value / safeTotal) * 360;
    cursor = endAngle;
    return {endAngle, index, slice, startAngle};
  });
  const highlightIndex = categoryHighlight?.index ?? -1;
  const activeStoryId = scheduledStory?.annotation.id ?? activeCategoryMovement?.id;
  const highlightText = getHighlightOverlay(videoInput, activeStoryId)?.annotation
    ?? scheduledStory?.annotation.headline;
  const storyBox = getVisualBox(videoInput, 'story_text_box');
  const dateBox = getVisualBox(videoInput, 'current_date_box');
  const categoryStoryFontSize = videoInput.visual_spec?.typography.axis_size ?? 22;
  const categoryStoryWrap = useMemo(
    () => resolveHighlightTextWrap(
      highlightText ?? '',
      storyBox?.width ?? canvas.width * 0.76,
      categoryStoryFontSize,
    ),
    [canvas.width, categoryStoryFontSize, highlightText, storyBox?.width],
  );
  const storyX = storyBox == null ? canvas.width / 2 : storyBox.x + storyBox.width / 2;
  const storyY = storyBox == null ? 48 : storyBox.y + storyBox.height / 2;
  const directLabelSize = resolvedPie?.label_font_size
    ?? videoInput.visual_spec?.typography.label_size
    ?? videoInput.design_profile.line_label_size;
  const stableDecimalPlaces = useMemo(
    () => resolveStableDecimalPlaces([
      ...chartSpec.slice_data.map((item) => item.value),
      ...chartSpec.category_timeline.flatMap((item) => item.values.map((value) => value.value)),
    ], videoInput),
    [chartSpec.category_timeline, chartSpec.slice_data, videoInput],
  );
  const sliceLabelTexts = slices.map((slice) => [
    chartSpec.show_slice_labels ? getCategoryLabel(videoInput, slice.category) : '',
    chartSpec.show_slice_percentages ? formatValue(slice.value, videoInput, stableDecimalPlaces) : '',
  ].filter(Boolean).join('\n'));
  const sliceLabelMaximumWidth = resolvedPie?.label_maximum_width != null
    ? resolvedPie.label_maximum_width * canvas.width
    : Math.min(canvas.width * 0.24, Math.max(150, canvas.width * 0.14));
  const sliceLabelWidths = slices.map((slice) => {
    const resolvedLabelWidth = resolvedPie?.label_widths[slice.category];
    return resolvedLabelWidth == null
      ? sliceLabelMaximumWidth
      : resolvedLabelWidth * canvas.width;
  });
  const labelBounds = resolvedPie?.label_bounds == null
    ? {
        bottom: chartSpec.chart_type === 'pie' && dateBox != null ? dateBox.y - 32 : canvas.height - 48,
        left: 32,
        right: canvas.width - 32,
        top: Math.max(110, storyBox == null ? 110 : storyBox.y + storyBox.height + 22),
      }
    : {
        bottom: (resolvedPie.label_bounds.y + resolvedPie.label_bounds.height) * canvas.height,
        left: resolvedPie.label_bounds.x * canvas.width,
        right: (resolvedPie.label_bounds.x + resolvedPie.label_bounds.width) * canvas.width,
        top: resolvedPie.label_bounds.y * canvas.height,
      };
  const labelGap = resolvedPie?.label_gap == null
    ? Math.max(12, directLabelSize * 0.5)
    : resolvedPie.label_gap * canvas.width;
  const sliceLabelLayouts = layoutPieLabels(
    pieSlices.map(({endAngle, slice, startAngle}, index) => ({
      endAngle,
      fontSize: directLabelSize,
      id: slice.category,
      maximumWidth: sliceLabelWidths[index]!,
      measuredWidth: resolvedPie?.label_text_widths[slice.category] == null
        ? undefined : resolvedPie.label_text_widths[slice.category]! * canvas.width,
      measuredHeight: resolvedPie?.label_heights[slice.category] == null
        ? undefined : resolvedPie.label_heights[slice.category]! * canvas.height,
      startAngle,
      text: sliceLabelTexts[index]!,
    })),
    centerX,
    centerY,
    maximumRadius,
    labelBounds,
    labelGap,
  );
  const radius = maximumRadius;
  const innerRadius = chartSpec.chart_type === 'donut'
    ? radius * (resolvedPie?.inner_radius != null && maximumRadius > 0
      ? (resolvedPie.inner_radius * canvas.width) / maximumRadius
      : videoInput.design_profile.donut_inner_radius)
    : 0;
  const donutTextSize = Math.min(
    videoInput.visual_spec?.typography.current_date_size ?? 36,
    innerRadius * 0.24,
  );

  return (
    <AbsoluteFill style={getPageStyle(videoInput)}>
      <ChartBackground videoInput={videoInput} />
      <div style={content}>
        <ChartFontAssets videoInput={videoInput} />
        {videoInput.design_profile.show_chart_title && videoInput.visual_spec == null ? <h1 style={getTitleStyle(videoInput)}>{videoInput.title}</h1> : null}
        <div style={getChartAreaStyle(videoInput)}>
          <svg aria-label={`${chartSpec.chart_type} chart`} role="img" style={getChartStyle(videoInput)} viewBox={getChartViewBox(videoInput)}>
            <title>{videoInput.title}</title>
            <ResolvedTitle videoInput={videoInput} />
            <LayoutDiagnostics videoInput={videoInput} />
            {pieSlices.map(({endAngle, index, slice, startAngle}) => {
              const portion = slice.value / safeTotal;
              const gapAngle = Math.min(4, (videoInput.design_profile.pie_spacing / radius) * (180 / Math.PI));
              const drawnStartAngle = startAngle + gapAngle / 2;
              const drawnEndAngle = endAngle - gapAngle / 2;
              if (slice.value === 0) {
                return null;
              }
              const isFocused = index === highlightIndex;
              const markOpacity = categoryHighlight != null && !isFocused
                ? 1 - highlightOpacity * (1 - videoInput.design_profile.highlight_visuals.non_highlighted_opacity)
                : 1;
              const emphasisColor = videoInput.design_profile.highlight_visuals.zone_color ?? videoInput.design_profile.accent;
              if (portion === 1) {
                return chartSpec.chart_type === 'donut'
                  ? <circle cx={centerX} cy={centerY} fill="none" key={slice.category} opacity={markOpacity} r={(radius + innerRadius) / 2} stroke={getSeriesColor(videoInput, index, undefined, slice.category)} strokeWidth={radius - innerRadius} style={isFocused ? {filter: `drop-shadow(0 0 8px ${emphasisColor}) brightness(1.12)`} : undefined} />
                  : <circle cx={centerX} cy={centerY} fill={getSeriesColor(videoInput, index, undefined, slice.category)} key={slice.category} opacity={markOpacity} r={radius} stroke={isFocused ? emphasisColor : 'none'} strokeOpacity={isFocused ? highlightOpacity : 0} strokeWidth={isFocused ? 5 : 0} style={isFocused && highlightOpacity > 0 ? {filter: `drop-shadow(0 0 8px ${emphasisColor}) brightness(1.12)`} : undefined} />;
              }
              return <path d={pieSegmentPath(centerX, centerY, radius, drawnStartAngle, drawnEndAngle, innerRadius)} fill={getSeriesColor(videoInput, index, undefined, slice.category)} key={slice.category} opacity={markOpacity} stroke={isFocused ? emphasisColor : 'none'} strokeLinejoin="round" strokeOpacity={isFocused ? highlightOpacity : 0} strokeWidth={isFocused ? 5 : 0} style={isFocused && highlightOpacity > 0 ? {filter: `drop-shadow(0 0 8px ${emphasisColor}) brightness(1.12)`} : undefined} />;
            })}
            <HighlightStoryText fontSize={categoryStoryFontSize} lines={categoryStoryWrap.lines} opacity={highlightOpacity} text={highlightText} videoInput={videoInput} x={storyX} y={storyY} />
            {chartSpec.chart_type === 'donut' ? (
              <>
                <text fill={videoInput.design_profile.muted} fontSize={donutTextSize} fontWeight={getTextWeight(videoInput)} dominantBaseline="central" textAnchor="middle" x={centerX} y={centerY - donutTextSize * 0.57}>Current</text>
                <text fill={videoInput.design_profile.foreground} fontSize={donutTextSize} fontWeight={getTextWeight(videoInput)} dominantBaseline="central" textAnchor="middle" x={centerX} y={centerY + donutTextSize * 0.57}>
                  {currentTimestamp == null ? getResolvedCurrentDate(videoInput, frame, formatValue(safeTotal, videoInput)) : getResolvedCurrentDate(videoInput, frame, formatCurrentTemporalTime(Date.parse(currentTimestamp), temporalGranularity))}
                </text>
              </>
            ) : null}
            {slices.map((slice) => {
              const layout = sliceLabelLayouts.find((item) => item.id === slice.category);
              if (layout == null) return null;
              const labelLines = layout.lines;
              if (!chartSpec.show_slice_labels && !chartSpec.show_slice_percentages) {
                return null;
              }
              return (
                <g key={`slice-label-${slice.category}`}>
                  <text fill={videoInput.design_profile.foreground} fontSize={directLabelSize} fontWeight={getTextWeight(videoInput)} textAnchor="middle" x={layout.textX} y={layout.textY}>
                    {labelLines.map((line, lineIndex) => <tspan dy={lineIndex === 0 ? `${0.33 - (labelLines.length - 1) * 0.56}em` : '1.12em'} key={`${slice.category}-${lineIndex}`} x={layout.textX}>{line}</tspan>)}
                  </text>
                </g>
              );
            })}
            {currentTimestamp != null && chartSpec.chart_type !== 'donut' ? (
              <text fill={videoInput.design_profile.foreground} fontSize={videoInput.visual_spec?.typography.current_date_size ?? videoInput.design_profile.axis_label_size * 1.3} fontWeight={getTextWeight(videoInput)} textAnchor="middle" x={canvas.width / 2} y={dateBox == null ? 535 : dateBox.y + dateBox.height / 2}>
                Current: {getResolvedCurrentDate(videoInput, frame, formatCurrentTemporalTime(Date.parse(currentTimestamp), temporalGranularity))}
              </text>
            ) : null}
          </svg>
        </div>
      </div>
    </AbsoluteFill>
  );
};

const DataReelBar: FC<{videoInput: VideoInput}> = ({videoInput}) => {
  const frame = useCurrentFrame();
  const chartSpec = videoInput.chart_spec!;
  const axisLabelColor = videoInput.design_profile.axis_label_color ?? videoInput.design_profile.foreground;
  const axisLabelSize = videoInput.design_profile.axis_label_size;
  const dataTimelineFrames = getDataTimelineFrameCount(videoInput.fps, videoInput.duration_seconds, videoInput.data_timeline_seconds);
  const temporalState = useMemo(
    () => createTemporalChartStateEvaluator(chartSpec.category_timeline, videoInput.fps, dataTimelineFrames, videoInput.visual_spec?.time_axis),
    [chartSpec.category_timeline, dataTimelineFrames, videoInput.fps, videoInput.visual_spec?.time_axis],
  ).evaluate(frame);
  const currentTimestamp = temporalState.timestamp;
  const timelineRange = getTimestampRange(chartSpec.category_timeline.map((item) => item.timestamp));
  const temporalGranularity = getTemporalGranularity({
    start: Date.parse(chartSpec.category_timeline[0]?.timestamp ?? videoInput.points[0]?.timestamp ?? '1970-01-01T00:00:00Z'),
    end: Date.parse(chartSpec.category_timeline.at(-1)?.timestamp ?? videoInput.points.at(-1)?.timestamp ?? '1970-01-01T00:00:00Z'),
  });
  const resolvedBar = videoInput.visual_spec?.bar;
  const raceEnabled = resolvedBar?.race_enabled ?? (videoInput.design_profile.bar_race_enabled && chartSpec.category_timeline.length > 0);
  const bars = getBarPresentationValues(
    chartSpec.bar_data, temporalState,
    raceEnabled,
  );
  const visibleBars = raceEnabled
    ? selectTopRankedValues(bars, resolvedBar?.race_top_n ?? videoInput.design_profile.bar_race_top_n)
    : bars;
  const inferredCategoryDomain = useMemo(
    () => getCategoryValueDomain(chartSpec.category_timeline, chartSpec.bar_data),
    [chartSpec],
  );
  const staticCategoryDomain = videoInput.visual_spec?.axes?.y_domain == null
    ? inferredCategoryDomain
    : {minimum: videoInput.visual_spec.axes.y_domain[0], maximum: videoInput.visual_spec.axes.y_domain[1]};
  const temporalAxis = useMemo(() => createBarValueAxisEvaluator(
    chartSpec, videoInput.design_profile.dynamic_axis_scaling,
    staticCategoryDomain, videoInput.visual_spec?.axes?.upward_scale,
  ), [chartSpec, videoInput.design_profile.dynamic_axis_scaling, staticCategoryDomain.minimum, staticCategoryDomain.maximum, videoInput.visual_spec]);
  const dynamicAxis = temporalAxis.dynamic;
  const {minimum, maximum} = temporalAxis.evaluate(temporalState.currentTime);
  const range = maximum - minimum || 1;
  const isHorizontal = chartSpec.chart_type === 'horizontal_bar';
  const showBarAxes = resolvedBar?.show_axes ?? videoInput.design_profile.show_bar_axes;
  const showGrid = showBarAxes && videoInput.design_profile.show_grid && (chartSpec.axes.show_y_grid ?? true);
  const barTicks = dynamicAxis
    ? getTicksWithinDomain({minimum, maximum}).map((value) => ({value, label: formatValue(value, videoInput)}))
    : videoInput.visual_spec?.axes?.y_ticks ?? [];
  const gridValues = barTicks.map((tick) => Number(tick.value));
  // The top band is reserved exclusively for readable highlight story text.
  const plot = getResolvedPlotBounds(videoInput);
  const dateBox = getVisualBox(videoInput, 'current_date_box');
  const storyBox = getVisualBox(videoInput, 'story_text_box');
  const xAxisTitleBox = getVisualBox(videoInput, 'x_axis_title_box');
  const yAxisTitleBox = getVisualBox(videoInput, 'y_axis_title_box');
  const timelineLabel = chartSpec.category_timeline.length > 0
    ? `${formatTimestamp(chartSpec.category_timeline[0]!.timestamp, timelineRange)} - ${formatTimestamp(chartSpec.category_timeline[chartSpec.category_timeline.length - 1]!.timestamp, timelineRange)}`
    : isHorizontal ? chartSpec.labels.y : chartSpec.labels.x;
  const categoryMovement = videoInput.primary_movement_id == null
    ? null
    : videoInput.movements.find((movement) => movement.id === videoInput.primary_movement_id) ?? null;
  const scheduledHighlight = getScheduledHighlightState(
    frame,
    videoInput.fps,
    videoInput.highlight_timeline,
    videoInput.movements,
  );
  const scheduledStory = getScheduledStoryState(
    frame,
    videoInput.fps,
    videoInput.highlight_timeline,
    videoInput.story_annotations,
  );
  const activeCategoryMovement = videoInput.highlight_timeline.length > 0
    ? scheduledHighlight?.movement ?? null
    : categoryMovement;
  const activeCategoryTarget = scheduledStory == null
    ? activeCategoryMovement
    : {series_id: scheduledStory.annotation.related_series_ids[0] ?? null};
  const categoryHighlight = getCategoryFocus(
    videoInput.category_series_ids,
    bars,
    activeCategoryTarget,
  );
  const highlightOpacity = videoInput.design_profile.highlight_visuals.enabled
    ? (scheduledStory?.opacity ?? scheduledHighlight?.opacity ?? (categoryHighlight == null ? 0 : 1))
    : 0;
  const activeStoryId = scheduledStory?.annotation.id ?? activeCategoryMovement?.id;
  const highlightText = getHighlightOverlay(videoInput, activeStoryId)?.annotation
    ?? scheduledStory?.annotation.headline;
  const categoryStoryFontSize = videoInput.visual_spec?.typography.axis_size ?? 22;
  const canvas = getResolvedCanvasSize(videoInput);
  const categoryStoryWrap = useMemo(
    () => resolveHighlightTextWrap(
      highlightText ?? '',
      storyBox?.width ?? canvas.width * 0.76,
      categoryStoryFontSize,
    ),
    [canvas.width, categoryStoryFontSize, highlightText, storyBox?.width],
  );
  const storyX = storyBox == null ? canvas.width / 2 : storyBox.x + storyBox.width / 2;
  const storyY = storyBox == null ? 48 : storyBox.y + storyBox.height / 2;
  const directLabelSize = videoInput.visual_spec?.typography.label_size ?? videoInput.design_profile.line_label_size;
  const stableDecimalPlaces = useMemo(
    () => resolveStableDecimalPlaces([
      ...chartSpec.bar_data.map((item) => item.value),
      ...chartSpec.category_timeline.flatMap((item) => item.values.map((value) => value.value)),
    ], videoInput),
    [chartSpec.bar_data, chartSpec.category_timeline, videoInput],
  );

  return (
    <AbsoluteFill style={getPageStyle(videoInput)}>
      <ChartBackground videoInput={videoInput} />
      <div style={content}>
        <ChartFontAssets videoInput={videoInput} />
        {videoInput.design_profile.show_chart_title && videoInput.visual_spec == null ? <h1 style={getTitleStyle(videoInput)}>{videoInput.title}</h1> : null}
        <div style={getChartAreaStyle(videoInput)}>
          <svg aria-label={`${isHorizontal ? 'Horizontal' : 'Vertical'} bar chart`} role="img" style={getChartStyle(videoInput)} viewBox={getChartViewBox(videoInput)}>
            <title>{videoInput.title}</title>
            <ResolvedTitle videoInput={videoInput} />
            <LayoutDiagnostics videoInput={videoInput} />
            {showGrid ? (isHorizontal
              ? visibleBars.map((_, index) => <line key={`grid-row-${index}`} opacity={0.22} stroke={videoInput.design_profile.muted} strokeWidth={1.5} x1={plot.x} x2={plot.x + plot.width} y1={plot.y + (index * plot.height) / visibleBars.length} y2={plot.y + (index * plot.height) / visibleBars.length} />)
              : gridValues.map((value) => { const y = plot.y + (1 - (value - minimum) / range) * plot.height; return <line key={`grid-value-${value}`} opacity={0.22} stroke={videoInput.design_profile.muted} strokeWidth={1.5} x1={plot.x} x2={plot.x + plot.width} y1={y} y2={y} />; })) : null}
            <HighlightStoryText fontSize={categoryStoryFontSize} lines={categoryStoryWrap.lines} opacity={highlightOpacity} text={highlightText} videoInput={videoInput} x={storyX} y={storyY} />
            {isHorizontal ? visibleBars.map((datum, index) => {
              const rowHeight = plot.height / (resolvedBar?.slot_count ?? visibleBars.length);
              const barHeight = Math.max(20, rowHeight - 16);
              const baseline = Math.min(maximum, Math.max(minimum, 0));
              const zeroX = plot.x + ((baseline - minimum) / range) * plot.width;
              const valueX = plot.x + ((Math.max(minimum, datum.value) - minimum) / range) * plot.width;
              const x = Math.min(zeroX, valueX);
              const width = Math.abs(valueX - zeroX);
              const y = plot.y + getBarSlotPosition(datum.rankPosition, resolvedBar?.slot_count ?? visibleBars.length) * rowHeight + (rowHeight - barHeight) / 2;
              const isFocused = categoryHighlight?.category === datum.category;
              const markOpacity = categoryHighlight != null && !isFocused
                ? 1 - highlightOpacity * (1 - videoInput.design_profile.highlight_visuals.non_highlighted_opacity)
                : 1;
              const label = formatValue(datum.value, videoInput, stableDecimalPlaces);
              const barEnd = datum.value < 0 ? x : x + width;
              const labelPlacement = getHorizontalBarValueLabelPlacement(barEnd);
              const categoryLines = directLabelLines(
                getCategoryLabel(videoInput, datum.category),
                Math.max(9, Math.floor((plot.x - 36) / Math.max(1, directLabelSize * 0.56))),
              );
              return (
                <g key={datum.category}>
                  <text fill={axisLabelColor} fontSize={directLabelSize} fontWeight={getTextWeight(videoInput)} textAnchor="end" x={plot.x - 18} y={y + barHeight / 2 - ((categoryLines.length - 1) * directLabelSize * 0.52)}>
                    {categoryLines.map((line, lineIndex) => <tspan dy={lineIndex === 0 ? 0 : '1.04em'} key={`${datum.category}-${lineIndex}`} x={plot.x - 18}>{line}</tspan>)}
                  </text>
                  <rect fill={getSeriesColor(videoInput, index, undefined, datum.category)} height={barHeight} opacity={markOpacity} rx={resolvedBar?.corner_radius ?? videoInput.design_profile.bar_corner_radius} stroke={isFocused ? videoInput.design_profile.highlight_visuals.zone_color ?? videoInput.design_profile.accent : 'none'} strokeOpacity={isFocused ? highlightOpacity : 0} strokeWidth={isFocused ? 4 : 0} style={isFocused && highlightOpacity > 0 ? {filter: `drop-shadow(0 0 8px ${videoInput.design_profile.highlight_visuals.zone_color ?? videoInput.design_profile.accent}) brightness(1.12)`} : undefined} width={width} x={x} y={y} />
                  <text fill={axisLabelColor} fontSize={directLabelSize} fontWeight={getTextWeight(videoInput)} textAnchor={labelPlacement.textAnchor} x={labelPlacement.x} y={y + barHeight / 2 + 8}>
                    {label}
                  </text>
                </g>
              );
            }) : visibleBars.map((datum, index) => {
              const slotWidth = plot.width / (resolvedBar?.slot_count ?? visibleBars.length);
              const barWidth = slotWidth * (resolvedBar?.width_ratio ?? 0.68);
              const baseline = Math.min(maximum, Math.max(minimum, 0));
              const zeroY = plot.y + ((maximum - baseline) / range) * plot.height;
              const valueY = plot.y + ((maximum - Math.max(minimum, datum.value)) / range) * plot.height;
              const height = Math.abs(valueY - zeroY);
              const slotPosition = raceEnabled ? getBarSlotPosition(datum.rankPosition, resolvedBar?.slot_count ?? visibleBars.length) : index;
              const x = plot.x + slotPosition * slotWidth + (slotWidth - barWidth) / 2;
              const y = Math.min(zeroY, valueY);
              const isFocused = categoryHighlight?.category === datum.category;
              const markOpacity = categoryHighlight != null && !isFocused
                ? 1 - highlightOpacity * (1 - videoInput.design_profile.highlight_visuals.non_highlighted_opacity)
                : 1;
              const label = formatValue(datum.value, videoInput, stableDecimalPlaces);
              const valueLabelGap = resolvedBar?.value_label_gap ?? 12;
              const labelY = datum.value < 0 ? y + height + valueLabelGap : y - valueLabelGap;
              const categoryY = plot.y + plot.height + (resolvedBar?.category_label_gap ?? 12) + (minimum < 0 ? (resolvedBar?.value_label_height ?? directLabelSize * 1.2) + valueLabelGap : 0);
              const categoryLines = resolvedBar?.category_lines[datum.category] ?? directLabelLines(
                getCategoryLabel(videoInput, datum.category),
                Math.max(8, Math.floor(slotWidth / Math.max(1, directLabelSize * 0.56))),
              );
              return (
                <g key={datum.category}>
                  <rect fill={getSeriesColor(videoInput, index, undefined, datum.category)} height={height} opacity={markOpacity} rx={resolvedBar?.corner_radius ?? videoInput.design_profile.bar_corner_radius} stroke={isFocused ? videoInput.design_profile.highlight_visuals.zone_color ?? videoInput.design_profile.accent : 'none'} strokeOpacity={isFocused ? highlightOpacity : 0} strokeWidth={isFocused ? 4 : 0} style={isFocused && highlightOpacity > 0 ? {filter: `drop-shadow(0 0 8px ${videoInput.design_profile.highlight_visuals.zone_color ?? videoInput.design_profile.accent}) brightness(1.12)`} : undefined} width={barWidth} x={x} y={y} />
                  <text dominantBaseline={datum.value < 0 ? 'text-before-edge' : 'text-after-edge'} fill={axisLabelColor} fontSize={directLabelSize} fontWeight={getTextWeight(videoInput)} textAnchor="middle" x={x + barWidth / 2} y={labelY}>
                    {label}
                  </text>
                  <text dominantBaseline="text-before-edge" fill={axisLabelColor} fontSize={directLabelSize} fontWeight={getTextWeight(videoInput)} textAnchor="middle" x={x + barWidth / 2} y={categoryY}>
                    {categoryLines.map((line, lineIndex) => <tspan dy={lineIndex === 0 ? 0 : resolvedBar?.category_line_height ?? directLabelSize * 1.16} key={`${datum.category}-${lineIndex}`} x={x + barWidth / 2}>{line}</tspan>)}
                  </text>
                </g>
              );
            })}
            {showBarAxes ? <line stroke={axisLabelColor} strokeWidth={2} x1={isHorizontal ? plot.x + ((0 - minimum) / range) * plot.width : plot.x} x2={isHorizontal ? plot.x + ((0 - minimum) / range) * plot.width : plot.x + plot.width} y1={isHorizontal ? plot.y : plot.y + (maximum / range) * plot.height} y2={isHorizontal ? plot.y + plot.height : plot.y + (maximum / range) * plot.height} /> : null}
            {showBarAxes ? barTicks.map((tick) => {
              const value = Number(tick.value);
              if (isHorizontal) {
                const x = plot.x + ((value - minimum) / range) * plot.width;
                return <text fill={axisLabelColor} fontSize={axisLabelSize} key={`bar-tick-${tick.label}`} textAnchor="middle" x={x} y={plot.y + plot.height + axisLabelSize * 1.35}>{tick.label}</text>;
              }
              const y = plot.y + (1 - (value - minimum) / range) * plot.height;
              return <text dominantBaseline="middle" fill={axisLabelColor} fontSize={axisLabelSize} key={`bar-tick-${tick.label}`} textAnchor="end" x={plot.x - 14} y={y}>{tick.label}</text>;
            }) : null}
            {showBarAxes && videoInput.design_profile.show_axis_titles && xAxisTitleBox != null && yAxisTitleBox != null ? <>
              <text fill={axisLabelColor} fontSize={videoInput.design_profile.axis_title_size} fontWeight={getTextWeight(videoInput)} textAnchor="middle" x={xAxisTitleBox.x + xAxisTitleBox.width / 2} y={xAxisTitleBox.y + xAxisTitleBox.height / 2}>{isHorizontal ? chartSpec.labels.y : chartSpec.labels.x}</text>
              <text fill={axisLabelColor} fontSize={videoInput.design_profile.axis_title_size} fontWeight={getTextWeight(videoInput)} textAnchor="middle" transform={`translate(${yAxisTitleBox.x + yAxisTitleBox.width / 2} ${yAxisTitleBox.y + yAxisTitleBox.height / 2}) rotate(-90)`}>{isHorizontal ? chartSpec.labels.x : chartSpec.labels.y}</text>
            </> : null}
            <text fill={axisLabelColor} fontSize={videoInput.visual_spec?.typography.current_date_size ?? axisLabelSize * 1.3} fontWeight={getTextWeight(videoInput)} textAnchor="middle" x={canvas.width / 2} y={dateBox == null ? plot.y + plot.height + 54 : dateBox.y + dateBox.height / 2}>
              {currentTimestamp == null ? timelineLabel : `Current: ${getResolvedCurrentDate(videoInput, frame, formatCurrentTemporalTime(Date.parse(currentTimestamp), temporalGranularity))}`}
            </text>
          </svg>
        </div>
      </div>
    </AbsoluteFill>
  );
};

export const DataReelShort: FC<VideoInput> = (props) => {
  const videoInput = useMemo(() => parseVideoInput(props), [props]);
  if (videoInput.chart_spec?.chart_type === 'pie' || videoInput.chart_spec?.chart_type === 'donut') {
    return <DataReelPie videoInput={videoInput} />;
  }
  if (videoInput.chart_spec?.chart_type === 'vertical_bar' || videoInput.chart_spec?.chart_type === 'horizontal_bar') {
    return <DataReelBar videoInput={videoInput} />;
  }
  const frame = useCurrentFrame();
  const canvas = getResolvedCanvasSize(videoInput);
  const dataTimelineFrames = getLineRevealFrameCount(videoInput.fps, videoInput.duration_seconds);
  const legacySeries: TimeSeries = {
    schema: 'datareel.time-series',
    schema_version: '1.0',
    source: videoInput.chart_spec?.data.series_id ?? 'legacy-series',
    label: videoInput.label,
    unit: videoInput.unit,
    unit_metadata: videoInput.unit_metadata,
    formatting: videoInput.formatting,
    points: videoInput.points,
  };
  const chartSeries = videoInput.series.length > 0 ? videoInput.series : [legacySeries];
  const allPoints = useMemo(() => videoInput.series.length
    ? videoInput.series.flatMap(series => series.points) : videoInput.points,
  [videoInput.series, videoInput.points]);
  const fullDomain = getTimeDomain(allPoints);
  const expandingDomain = videoInput.design_profile.line_animation_mode === 'expanding-domain';
  const axis = videoInput.visual_spec?.time_axis;
  const displayTime = (timestamp: number) => toDisplayTime(timestamp, axis);
  const displayDomain = {start: displayTime(fullDomain.start), end: displayTime(fullDomain.end)};
  const currentTime = getCanonicalTemporalPosition(fullDomain, frame, dataTimelineFrames, axis).timestamp;
  const initialVisibleSpan = useMemo(() => getInitialFollowWindow(
    axis ? axis.display.map(time => ({timestamp: new Date(time).toISOString(), value: 0})) : allPoints
  ), [allPoints, axis]);
  const revealingDomain = getRevealingVisibleDomain(displayDomain, displayTime(currentTime), 0.75, initialVisibleSpan);
  const visibleDomain = expandingDomain
    ? revealingDomain.visibleDomain
    : displayDomain;
  const mapTimestampToX: typeof mapCoordinateToX = (timestamp, domain, bounds) =>
    mapCoordinateToX(displayTime(typeof timestamp === 'string' ? Date.parse(timestamp) : timestamp), domain, bounds);
  const lineBounds = getResolvedPlotBounds(videoInput);
  const dateBox = getVisualBox(videoInput, 'current_date_box');
  const storyBox = getVisualBox(videoInput, 'story_text_box');
  const xAxisTitleBox = getVisualBox(videoInput, 'x_axis_title_box');
  const yAxisTitleBox = getVisualBox(videoInput, 'y_axis_title_box');
  const inferredValueDomain = getValueDomain(allPoints, videoInput.unit);
  const stableDecimalPlaces = useMemo(
    () => resolveStableDecimalPlaces(allPoints.map((point) => point.value), videoInput),
    [allPoints, videoInput],
  );
  const chartSpec = videoInput.chart_spec;
  const requestedValueDomain = chartSpec?.axes.y_min == null
    ? inferredValueDomain
    : {minimum: chartSpec.axes.y_min, maximum: chartSpec.axes.y_max!};
  const niceTicks = getNiceTicks(requestedValueDomain.minimum, requestedValueDomain.maximum);
  const resolvedYDomain = videoInput.visual_spec?.axes?.y_domain;
  const temporalAxis = useMemo(() => createUpwardAxisEvaluator(
    chartSeries.map((series) => series.points), videoInput.visual_spec?.axes?.upward_scale,
  ), [chartSeries, videoInput.visual_spec]);
  const dynamicAxis = fullDomain.start < fullDomain.end && isDynamicValueAxisEnabled(
    videoInput.design_profile.dynamic_axis_scaling, videoInput.unit, chartSpec?.axes,
  );
  const staticValueDomain = resolvedYDomain == null
    ? {minimum: niceTicks.minimum, maximum: niceTicks.maximum}
    : {minimum: resolvedYDomain[0], maximum: resolvedYDomain[1]};
  const valueDomain = dynamicAxis ? temporalAxis.evaluate(currentTime) : staticValueDomain;
  const showXAxis = chartSpec?.axes.show_x_axis ?? true;
  const showYAxis = chartSpec?.axes.show_y_axis ?? true;
  const showYGrid = (chartSpec?.axes.show_y_grid ?? true) && videoInput.design_profile.show_grid;
  const axisLabelColor = videoInput.design_profile.axis_label_color ?? videoInput.design_profile.foreground;
  const showAxisTitles = videoInput.design_profile.show_axis_titles;
  const gridValues = dynamicAxis ? getTicksWithinDomain(valueDomain) : videoInput.visual_spec?.axes != null
    ? videoInput.visual_spec.axes.y_ticks.map((tick) => Number(tick.value))
    : niceTicks.values;
  const temporalGranularity = getTemporalGranularity(fullDomain);
  const initialTickPlan = useMemo(
    () => createTimeTickPlan(fullDomain, expandingDomain ? 10 : 6),
    [expandingDomain, fullDomain.start, fullDomain.end],
  );
  const revealingTickPlans = useMemo(
    () => createRevealingTickPlans(fullDomain),
    [fullDomain.start, fullDomain.end],
  );
  const domainSpan = displayDomain.end - displayDomain.start;
  const domainProgress = domainSpan <= 0 ? 1 : (displayTime(currentTime) - displayDomain.start) / domainSpan;
  const activeTickPlan = expandingDomain
    ? getRevealingTickPlan(revealingTickPlans, domainProgress)
    : initialTickPlan;
  const timeTicks = filterRevealedTicks(
    axis ? {...activeTickPlan, ticks: (videoInput.visual_spec?.axes?.x_ticks ?? []).flatMap(tick =>
      typeof tick.value === 'string' ? [{key: tick.value, label: tick.label, timestamp: Date.parse(tick.value)}] : []
    )} : activeTickPlan,
    visibleDomain,
    currentTime,
    lineBounds.width,
    videoInput.design_profile.axis_label_size,
    displayTime,
    videoInput.visual_spec?.text_metrics.label,
  );
  const currentLineTimestamp = new Date(currentTime).toISOString();
  const linePaths = chartSeries.flatMap((series, index) => {
    const coordinates = getPointsThroughTime(series.points, currentTime).map((point) => ({
      x: mapTimestampToX(point.timestamp, visibleDomain, lineBounds),
      y: mapValueToY(point.value, valueDomain, lineBounds),
    }));
    if (coordinates.length < 2 || coordinates.some((point) => !Number.isFinite(point.x) || !Number.isFinite(point.y))) {
      return [];
    }
    return [{index, path: pointsToSvgPath(coordinates), source: series.source}];
  });
  const labelPlans = videoInput.visual_spec?.line_labels ?? [];
  const labelLane = videoInput.visual_spec?.layout.legend_box;
  const calculatedEndpointLabels = positionEndpointLabels(
    chartSeries.flatMap((series) => {
      const endpoint = getPointsThroughTime(series.points, currentTime).at(-1)!;
      if (endpoint == null) return [];
      if (endpoint.value < valueDomain.minimum || endpoint.value > valueDomain.maximum) return [];
      const anchorX = mapTimestampToX(endpoint.timestamp, visibleDomain, lineBounds);
      const anchorY = mapValueToY(endpoint.value, valueDomain, lineBounds);
      if (!Number.isFinite(anchorX) || !Number.isFinite(anchorY) || !Number.isFinite(endpoint.value)) return [];
      const label = `${series.label} ${formatValue(endpoint.value, videoInput, stableDecimalPlaces)}`;
      const plan = labelPlans.find((item) => item.id === series.source);
      const plannedLines = plan == null ? null : [...plan.name_lines];
      if (plannedLines != null) {
        const value = formatValue(endpoint.value, videoInput, stableDecimalPlaces);
        if (plan!.value_inline) plannedLines[plannedLines.length - 1] += ` ${value}`;
        else plannedLines.push(value);
      }
      const labelSize = videoInput.visual_spec?.typography.label_size ?? videoInput.design_profile.line_label_size;
      const lines = plannedLines ?? wrapPresentationLabel(
        label,
        Math.max(10, Math.floor(
          (canvas.width - lineBounds.x - lineBounds.width - endpointLabelGap - 18)
          / Math.max(1, labelSize * 0.56),
        )),
      );
      return {
        source: series.source,
        label,
        height: plan == null ? labelSize * (1.2 + (lines.length - 1) * 1.16) : plan.height * canvas.height,
        labelX: plan == null || labelLane == null ? undefined : plan.icon_size
          ? anchorX + plan.icon_size / 2 + plan.icon_gap
          : Math.min(anchorX + endpointLabelGap, (labelLane.x + 0.006) * canvas.width),
        lines,
        anchorX,
        anchorY,
      };
    }),
    labelPlans.length && labelLane ? labelLane.y * canvas.height : lineBounds.y,
    labelPlans.length && labelLane ? (labelLane.y + labelLane.height) * canvas.height : canvas.height * 0.737,
    labelPlans.length ? 12 : 30,
  );
  const endpointLabels = calculatedEndpointLabels;
  const endpointCutouts = new Map(endpointLabels.flatMap((endpoint) => {
    const size = labelPlans.find((plan) => plan.id === endpoint.source)?.icon_size ?? 0;
    return size && videoInput.visual_spec?.series_icons_png[endpoint.source]
      ? [[endpoint.source, {x: endpoint.anchorX, y: endpoint.anchorY, radius: size / 2 - 0.5}] as const]
      : [];
  }));
  const resolvedTickLabels = new Map(
    (videoInput.visual_spec?.axes?.y_ticks ?? []).map((tick) => [Number(tick.value), tick.label]),
  );
  const fallbackPrimaryMovement = getPrimaryMovement(videoInput);
  const scheduledHighlights = getScheduledHighlightStates(
    frame,
    videoInput.fps,
    videoInput.highlight_timeline,
    videoInput.movements,
  );
  const scheduledStory = getScheduledStoryState(
    frame,
    videoInput.fps,
    videoInput.highlight_timeline,
    videoInput.story_annotations,
  );
  const activeResearchStory = scheduledStory != null && scheduledStory.annotation.source_type !== 'movement'
    ? scheduledStory
    : null;
  const visibleMovementIds = videoInput.visible_movement_ids ?? videoInput.movements.map((movement) => movement.id);
  const fallbackHighlights = fallbackPrimaryMovement == null ? [] : [{movement: fallbackPrimaryMovement, opacity: 1}];
  const activeHighlights = videoInput.highlight_timeline.length > 0 ? scheduledHighlights : fallbackHighlights;
  const renderedMovementHighlights = activeHighlights.flatMap(({movement, opacity}) => {
    const story = videoInput.story_annotations.find((item) => item.id === movement.id);
    const start = story?.display_start_timestamp ?? movement.start_timestamp;
    const end = story?.display_end_timestamp ?? movement.end_timestamp;
    if (!visibleMovementIds.includes(movement.id) || currentTime < Date.parse(end)) return [];
    const startX = mapTimestampToX(start, visibleDomain, lineBounds);
    const mappedEndX = mapTimestampToX(end, visibleDomain, lineBounds);
    const endX = Math.max(mappedEndX, startX + 0.01);
    if (!Number.isFinite(startX) || !Number.isFinite(endX)) return [];
    return [{
      id: movement.id,
      text: getHighlightOverlay(videoInput, movement.id)?.annotation,
      opacity: videoInput.design_profile.highlight_visuals.enabled ? opacity : 0,
      startX,
      endX,
    }];
  });
  const renderedResearchHighlights = activeResearchStory == null ? [] : (() => {
    const annotation = activeResearchStory.annotation;
    const displayStart = annotation.display_start_timestamp ?? annotation.start_timestamp;
    const displayEnd = annotation.display_end_timestamp ?? annotation.end_timestamp;
    if (currentTime < Date.parse(displayEnd)) return [];
    const startX = mapTimestampToX(displayStart, visibleDomain, lineBounds);
    const mappedEndX = mapTimestampToX(displayEnd, visibleDomain, lineBounds);
    if (!Number.isFinite(startX) || !Number.isFinite(mappedEndX)) return [];
    return [{
      id: annotation.id,
      text: getHighlightOverlay(videoInput, annotation.id)?.annotation ?? annotation.headline,
      opacity: videoInput.design_profile.highlight_visuals.enabled ? activeResearchStory.opacity : 0,
      startX,
      endX: Math.max(mappedEndX, startX + 0.01),
    }];
  })();
  const renderedHighlights = [...renderedMovementHighlights, ...renderedResearchHighlights];
  const finalDisplaySpan = revealingDomain.finalDomainEnd - displayDomain.start;
  const fullRangeWidth = expandingDomain && finalDisplaySpan > 0
    ? lineBounds.width * domainSpan / finalDisplaySpan
    : lineBounds.width;
  const highlightEnvelopes = renderedHighlights.flatMap((highlight) => {
    const envelope = resolveHighlightZoneEnvelope(
      {id: highlight.id, x: highlight.startX, width: highlight.endX - highlight.startX},
      {left: lineBounds.x, right: lineBounds.x + lineBounds.width},
      fullRangeWidth,
    );
    return envelope.expanded ? [{...envelope, opacity: highlight.opacity * envelope.strength}] : [];
  });
  const stableHighlightWraps = useMemo(() => {
    const candidates = [
      ...videoInput.movements.map((movement) => ({
        id: movement.id,
        text: getHighlightOverlay(videoInput, movement.id)?.annotation,
      })),
      ...videoInput.story_annotations
        .filter((annotation) => annotation.source_type !== 'movement')
        .map((annotation) => ({
          id: annotation.id,
          text: getHighlightOverlay(videoInput, annotation.id)?.annotation ?? annotation.headline,
        })),
    ];
    return Object.fromEntries(candidates.flatMap((candidate) => {
      const text = candidate.text;
      if (text == null || text.trim() === '') return [];
      const availableWidth = Math.min(
        storyBox?.width ?? lineBounds.width,
        canvas.width * 0.60,
      );
      return [[candidate.id, resolveHighlightTextWrap(
        text,
        availableWidth,
        videoInput.visual_spec?.typography.axis_size ?? videoInput.design_profile.axis_label_size,
        videoInput.visual_spec?.text_metrics.label,
      )]];
    }));
  }, [canvas.width, lineBounds.width, storyBox?.width, videoInput]);
  const highlightLayouts = layoutHighlightLabels(
    renderedHighlights.map((highlight) => highlightEnvelopes.find(zone => zone.id === highlight.id)
      ?? {id: highlight.id, x: highlight.startX, width: highlight.endX - highlight.startX}),
    Object.fromEntries(renderedHighlights.map((highlight) => [highlight.id, highlight.text])),
    {
      left: canvas.width * 0.04,
      right: canvas.width * 0.96,
      top: storyBox?.y ?? 18,
      // The title-to-plot lane is intentionally larger than the nominal text
      // box so three selected highlights can stack instead of being discarded.
      bottom: lineBounds.y - 16,
    },
    videoInput.visual_spec?.typography.axis_size ?? videoInput.design_profile.axis_label_size,
    stableHighlightWraps,
  );
  return (
    <AbsoluteFill style={getPageStyle(videoInput)}>
      <ChartBackground videoInput={videoInput} />
      <div style={content}>
        <ChartFontAssets videoInput={videoInput} />
        {videoInput.design_profile.show_chart_title && videoInput.visual_spec == null ? <h1 style={getTitleStyle(videoInput)}>{videoInput.title}</h1> : null}
        <div style={getChartAreaStyle(videoInput)}>
          <svg aria-label="Time-series line chart" role="img" style={getChartStyle(videoInput)} viewBox={getChartViewBox(videoInput)}>
            <defs>
              <clipPath id="plotize-line-plot"><rect x={lineBounds.x} y={lineBounds.y} width={lineBounds.width} height={lineBounds.height} /></clipPath>
              {linePaths.map(({source, index}) => {
                const cutout = endpointCutouts.get(source);
                return cutout && <mask key={source} id={`endpoint-mask-${index}`} maskUnits="userSpaceOnUse" x={0} y={0} width={canvas.width} height={canvas.height}>
                  <rect width={canvas.width} height={canvas.height} fill="white" />
                  <circle cx={cutout.x} cy={cutout.y} r={cutout.radius} fill="black" />
                </mask>;
              })}
            </defs>
            <title>{videoInput.title}</title>
            <ResolvedTitle videoInput={videoInput} />
            <LayoutDiagnostics videoInput={videoInput} />
            {gridValues.map((value) => {
              const y = mapValueToY(value, valueDomain, lineBounds);

              return (
                <g key={value}>
                  {showYGrid ? (
                    <line
                      stroke={videoInput.design_profile.muted}
                      strokeWidth={2}
                      x1={lineBounds.x}
                      x2={lineBounds.x + lineBounds.width}
                      y1={y}
                      y2={y}
                    />
                  ) : null}
                  {showYAxis ? (
                    <text
                      fill={axisLabelColor}
                      fontSize={videoInput.design_profile.axis_label_size}
                      fontWeight={getTextWeight(videoInput)}
                      textAnchor="end"
                      x={lineBounds.x - 18}
                      y={y + 8}
                    >
                      {resolvedTickLabels.get(value) ?? formatValue(value, videoInput, stableDecimalPlaces)}
                    </text>
                  ) : null}
                </g>
              );
            })}
            {showXAxis ? (
              <line
                stroke={axisLabelColor}
                strokeWidth={2}
                x1={lineBounds.x}
                x2={lineBounds.x + lineBounds.width}
                y1={lineBounds.y + lineBounds.height}
                y2={lineBounds.y + lineBounds.height}
              />
            ) : null}
            {showYAxis ? (
              <line
                stroke={axisLabelColor}
                strokeWidth={2}
                x1={lineBounds.x}
                x2={lineBounds.x}
                y1={lineBounds.y}
                y2={lineBounds.y + lineBounds.height}
              />
            ) : null}
            {highlightEnvelopes.map((envelope) => <rect
              fill={videoInput.design_profile.highlight_visuals.zone_color ?? videoInput.design_profile.accent}
              fillOpacity={clamp(envelope.opacity * Math.max(0.08, videoInput.design_profile.highlight_visuals.highlight_opacity * 0.65), 0, 1)}
              height={lineBounds.height}
              key={`zone-envelope-${envelope.id}`}
              stroke={videoInput.design_profile.highlight_visuals.zone_color ?? videoInput.design_profile.accent}
              strokeOpacity={clamp(envelope.opacity * 0.78, 0, 1)}
              strokeWidth={2}
              width={envelope.width}
              x={envelope.x}
              y={lineBounds.y}
            />)}
            {renderedHighlights.map((highlight) => <rect
              fill={videoInput.design_profile.highlight_visuals.zone_color ?? videoInput.design_profile.accent}
              height={lineBounds.height}
              key={`zone-${highlight.id}`}
              opacity={clamp(highlight.opacity * videoInput.design_profile.highlight_visuals.highlight_opacity, 0, 1)}
              width={highlight.endX - highlight.startX}
              x={highlight.startX}
              y={lineBounds.y}
            />)}
            {linePaths.map((linePath) => (
              <path
                d={linePath.path}
                clipPath="url(#plotize-line-plot)"
                mask={endpointCutouts.has(linePath.source) ? `url(#endpoint-mask-${linePath.index})` : undefined}
                fill="none"
                key={linePath.source}
                stroke={getSeriesColor(videoInput, linePath.index, linePath.source)}
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={videoInput.visual_spec?.typography.line_width ?? videoInput.design_profile.line_thickness}
              />
            ))}
            {endpointLabels.map((endpoint) => {
              const seriesIndex = chartSeries.findIndex((series) => series.source === endpoint.source);
              const seriesColor = getSeriesColor(videoInput, seriesIndex, endpoint.source);
              const color = videoInput.design_profile.line_label_color_mode === 'custom'
                ? videoInput.design_profile.line_label_color ?? seriesColor
                : seriesColor;
              const bitmap = videoInput.visual_spec?.series_icons_png[endpoint.source];
              const plan = labelPlans.find(item => item.id === endpoint.source);
              const iconSize = bitmap == null ? 0 : plan?.icon_size ?? 0;
              const textX = endpoint.labelX ?? endpoint.anchorX + endpointLabelGap;
              return (
                <g key={`endpoint-${endpoint.source}`}>
                  {endpoint.displaced ? <line stroke={seriesColor} strokeWidth={Math.max(1, videoInput.design_profile.line_thickness * 0.45)} x1={endpoint.anchorX + (iconSize ? iconSize / 2 : 3)} x2={textX - (iconSize ? 2 : 4)} y1={endpoint.anchorY} y2={endpoint.labelY} /> : null}
                  {iconSize ? <image className="series-endpoint-icon" x={endpoint.anchorX - iconSize / 2} y={endpoint.anchorY - iconSize / 2}
                    width={iconSize} height={iconSize} href={`data:image/png;base64,${bitmap}`} /> : null}
                  <text dominantBaseline="middle" fill={color} fontSize={videoInput.visual_spec?.typography.label_size ?? videoInput.design_profile.line_label_size} fontWeight={getTextWeight(videoInput)} textAnchor="start" x={textX} y={endpoint.labelY}>
                    {(endpoint.lines?.length ? endpoint.lines : [endpoint.label]).map((line, index, lines) => <tspan key={`${endpoint.source}-${index}`} x={textX} dy={index === 0 ? `${-(lines.length - 1) * 0.58}em` : '1.16em'}>{line}</tspan>)}
                  </text>
                </g>
              );
            })}
            {highlightLayouts.map((layout) => {
              const highlight = renderedHighlights.find((item) => item.id === layout.id)!;
              return <HighlightStoryText fontSize={videoInput.visual_spec?.typography.axis_size ?? videoInput.design_profile.axis_label_size} key={`story-${layout.id}`} lines={layout.lines} opacity={highlight.opacity} text={highlight.text} videoInput={videoInput} x={layout.x} y={layout.y} />;
            })}
            {showYAxis && showAxisTitles && chartSpec != null && yAxisTitleBox != null ? (
              <text fill={axisLabelColor} fontSize={videoInput.design_profile.axis_title_size} fontWeight={getTextWeight(videoInput)} textAnchor="middle" transform={`translate(${yAxisTitleBox.x + yAxisTitleBox.width / 2} ${yAxisTitleBox.y + yAxisTitleBox.height / 2}) rotate(-90)`}>
                {chartSpec.labels.y}
              </text>
            ) : null}
            {showXAxis ? (
              <>
                {timeTicks.map((tick) => {
                  const x = mapTimestampToX(new Date(tick.timestamp).toISOString(), visibleDomain, lineBounds);
                  return <text fill={axisLabelColor} fontSize={videoInput.design_profile.axis_label_size} fontWeight={getTextWeight(videoInput)} key={tick.key} textAnchor="middle" x={x} y={lineBounds.y + lineBounds.height + videoInput.design_profile.axis_label_size * 1.6}>{tick.label}</text>;
                })}
                {showAxisTitles && chartSpec != null && xAxisTitleBox != null ? (
                  <text
                    fill={axisLabelColor}
                    fontSize={videoInput.design_profile.axis_title_size}
                    fontWeight={getTextWeight(videoInput)}
                    textAnchor="middle"
                    x={xAxisTitleBox.x + xAxisTitleBox.width / 2}
                    y={xAxisTitleBox.y + xAxisTitleBox.height / 2}
                  >
                    {chartSpec.labels.x}
                  </text>
                ) : null}
              </>
            ) : null}
            {currentLineTimestamp != null ? <text fill={videoInput.design_profile.foreground} fontSize={videoInput.visual_spec?.typography.current_date_size ?? videoInput.design_profile.axis_label_size * 1.3} fontWeight={getTextWeight(videoInput)} textAnchor="middle" x={canvas.width / 2} y={dateBox == null ? lineBounds.y + lineBounds.height + 90 : dateBox.y + dateBox.height / 2}>Current: {getResolvedCurrentDate(videoInput, frame, formatCurrentTemporalTime(currentTime, temporalGranularity))}</text> : null}
          </svg>
        </div>
      </div>
    </AbsoluteFill>
  );
};
