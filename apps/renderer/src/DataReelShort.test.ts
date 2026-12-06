import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {fileURLToPath} from 'node:url';

test('line composition contains no highlight point marker elements', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  const lineCompositionSource = source.slice(source.indexOf('export const DataReelShort'));

  assert.equal(lineCompositionSource.includes('highlight-start-marker'), false);
  assert.equal(lineCompositionSource.includes('highlight-end-marker'), false);
  assert.equal(lineCompositionSource.replace(/<defs>[\s\S]*?<\/defs>/g, '').includes('<circle'), false);
});

test('uses resolved typography for title styling and does not render legacy background images', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes('visual.typography.title_color'));
  assert.ok(source.includes('visual.typography.title_stroke_size'));
  assert.ok(source.includes('visual.typography.title_stroke_color'));
  assert.ok(source.includes('getTextWeight(videoInput)'));
  assert.equal(source.includes('BackgroundLayer'), false);
  assert.equal(source.includes('background_image_data_url'), false);
});

test('category highlights emphasize one whole mark in a dedicated story region', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes('non_highlighted_opacity'));
  assert.ok(source.includes('brightness(1.12)'));
  assert.ok(source.includes('resolveHighlightTextWrap('));
  assert.ok(source.includes('videoInput.category_series_ids'));
  assert.ok(source.includes('lines={categoryStoryWrap.lines}'));
  assert.equal(source.includes('replaySegments'), false);
  assert.equal(source.includes('replayArc'), false);
  assert.equal(source.includes('highlightPulse'), false);
  assert.equal(source.includes('formatSignedShareChange'), false);
});

test('category labels use stable IDs and stay horizontal by default', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes('getCategorySeriesId(videoInput, category)'));
  assert.ok(source.includes('getCategoryLabel(videoInput, datum.category)'));
  assert.ok(source.includes('const categoryLines = directLabelLines('));
  assert.equal(source.includes('rotate(-35)'), false);
});

test('bar, pie, and donut derive category geometry from one temporal chart state authority', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes('createTemporalChartStateEvaluator(chartSpec.category_timeline'));
  assert.ok(source.includes('const slices = temporalState.values.length > 0'));
  assert.ok(source.includes('getBarPresentationValues('));
  assert.equal(source.includes('getBarRaceValuesAtTime('), false);
  assert.equal(source.includes("evaluateTimelineAtTime(chartSpec.category_timeline"), false);
  assert.ok(source.includes('getCanonicalTemporalPosition(fullDomain, frame, dataTimelineFrames, axis)'));
  assert.ok(source.includes('chartSpec.bar_data, temporalState,'));
});

test('line highlights render generated story text from every scheduled highlight', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  const lineCompositionSource = source.slice(source.indexOf('export const DataReelShort'));

  assert.ok(lineCompositionSource.includes('getScheduledHighlightStates('));
  assert.ok(lineCompositionSource.includes('renderedHighlights.map'));
  assert.ok(lineCompositionSource.includes('layoutHighlightLabels('));
  assert.equal(lineCompositionSource.includes('formatMovementDuration'), false);
});

test('research line stories share the movement region and title layout pipeline', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  const lineCompositionSource = source.slice(source.indexOf('export const DataReelShort'));

  assert.ok(lineCompositionSource.includes('const renderedResearchHighlights'));
  assert.ok(lineCompositionSource.includes('annotation.display_start_timestamp ?? annotation.start_timestamp'));
  assert.ok(lineCompositionSource.includes('const renderedHighlights = [...renderedMovementHighlights, ...renderedResearchHighlights]'));
  assert.ok(lineCompositionSource.includes('text={highlight.text}'));
  assert.equal(lineCompositionSource.includes('researchStoryWrap'), false);
});

test('edited movement and research regions use display timing rather than original evidence', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  const movementPath = source.slice(source.indexOf('const renderedMovementHighlights'), source.indexOf('const renderedResearchHighlights'));
  assert.ok(movementPath.includes('story?.display_start_timestamp ?? movement.start_timestamp'));
  assert.ok(movementPath.includes('story?.display_end_timestamp ?? movement.end_timestamp'));
  assert.ok(movementPath.includes('currentTime < Date.parse(end)'));
  assert.ok(movementPath.includes('mapTimestampToX(end, visibleDomain, lineBounds)'));
  assert.equal(movementPath.includes('currentTime < Date.parse(movement.end_timestamp)'), false);
  const researchPath = source.slice(source.indexOf('const renderedResearchHighlights'), source.indexOf('const renderedHighlights ='));
  assert.ok(researchPath.includes('currentTime < Date.parse(displayEnd)'));
  assert.equal(researchPath.includes('currentTime < Date.parse(annotation.start_timestamp)'), false);
});

test('whole-chart display override never falls back to a movement measured-series target', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  assert.equal((source.match(/scheduledStory == null\s*\? activeCategoryMovement\s*:\s*\{series_id: scheduledStory.annotation.related_series_ids\[0\] \?\? null\}/g) ?? []).length, 2);
});

test('short line highlights render a minimum-width envelope around the exact zone', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  const lineCompositionSource = source.slice(source.indexOf('export const DataReelShort'));

  assert.ok(lineCompositionSource.includes('resolveHighlightZoneEnvelope('));
  assert.ok(lineCompositionSource.includes('zone-envelope-${envelope.id}'));
  assert.ok(lineCompositionSource.includes('width={highlight.endX - highlight.startX}'));
  assert.ok(lineCompositionSource.includes('strokeOpacity={clamp(envelope.opacity * 0.78'));
});

test('line layers share the revealing current time, planned ticks, and visible domain', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  const lineCompositionSource = source.slice(source.indexOf('export const DataReelShort'));

  assert.ok(lineCompositionSource.includes('getRevealingVisibleDomain(displayDomain, displayTime(currentTime), 0.75, initialVisibleSpan)'));
  assert.ok(lineCompositionSource.includes('getPointsThroughTime(series.points, currentTime)'));
  assert.ok(lineCompositionSource.includes('createRevealingTickPlans(fullDomain)'));
  assert.ok(lineCompositionSource.includes('getRevealingTickPlan(revealingTickPlans, domainProgress)'));
  assert.ok(lineCompositionSource.includes('filterRevealedTicks('));
  assert.ok(lineCompositionSource.includes('currentTime,'));
  assert.ok(lineCompositionSource.includes('textAnchor="middle"'));
  assert.equal(lineCompositionSource.includes('timeTicks.map((tick, index)'), false);
  assert.equal(lineCompositionSource.includes('timeTicks.length - 1'), false);
  assert.equal(lineCompositionSource.includes('strokeDashoffset'), false);
  assert.ok(lineCompositionSource.includes('coordinates.length < 2'));
  assert.ok(lineCompositionSource.includes('endpoint == null'));
  assert.ok(lineCompositionSource.includes('<AbsoluteFill style={getPageStyle(videoInput)}>'));
  assert.equal(lineCompositionSource.includes('return null;'), false);
});

test('line composition uses moving direct endpoint labels instead of a legend', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  const lineCompositionSource = source.slice(source.indexOf('export const DataReelShort'));

  assert.ok(lineCompositionSource.includes('positionEndpointLabels'));
  assert.ok(lineCompositionSource.includes('endpoint.anchorX'));
  assert.ok(lineCompositionSource.includes('dominantBaseline="middle"'));
  assert.ok(lineCompositionSource.includes('endpoint.displaced ? <line'));
  assert.equal(lineCompositionSource.includes('y={endpoint.labelY + 7}'), false);
  assert.equal(lineCompositionSource.includes('legend_placement'), false);
});

test('line highlight geometry is scheduled independently from optional overlay text', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  const lineCompositionSource = source.slice(source.indexOf('export const DataReelShort'));

  assert.ok(lineCompositionSource.includes('const activeHighlights = videoInput.highlight_timeline.length > 0'));
  assert.ok(lineCompositionSource.includes('text={highlight.text}'));
  assert.ok(lineCompositionSource.includes('renderedHighlights.map((highlight) => <rect'));
  assert.equal(lineCompositionSource.includes('primaryOverlay ? primaryMovement'), false);
});

test('line endpoint labels include the continuously formatted current value', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.match(source, /const label = `\$\{series\.label\} \$\{formatValue\(endpoint\.value, videoInput, stableDecimalPlaces\)\}`/);
});

test('line renderer does not switch endpoint or tick layout at the final frame', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  const lineCompositionSource = source.slice(source.indexOf('export const DataReelShort'));

  assert.ok(lineCompositionSource.includes('const endpointLabels = calculatedEndpointLabels;'));
  assert.ok(lineCompositionSource.includes('dynamicAxis ? getTicksWithinDomain(valueDomain)'));
  assert.equal(lineCompositionSource.includes('isFinalDataFrame(frame, videoInput)'), false);
});

test('category charts use attached direct slice labels and a stable formatting precision', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes('layoutPieLabels('));
  assert.ok(source.includes('resolvedPie?.label_maximum_width'));
  assert.ok(source.includes('const radius = maximumRadius'));
  assert.equal(source.includes('fitPieLabelLayout('), false);
  assert.ok(source.includes('slice-label-${slice.category}'));
  assert.equal(source.includes('legend-${slice.category}'), false);
  assert.ok(source.includes('resolveStableDecimalPlaces('));
  assert.equal(source.includes('<polyline'), false);
  assert.ok(source.includes('textAnchor="middle"'));
});

test('line and bar labels share the unlimited presentation wrapper', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes('wrapPresentationLabel('));
  assert.equal(source.includes('return lines.length <= 2'), false);
  assert.ok(source.includes('getHorizontalBarValueLabelPlacement(barEnd)'));
});

test('resolved titles and multiline line labels use immutable cross-renderer plans', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  assert.ok(source.includes('visual.title?.lines ?? wrapChartTitle'));
  assert.ok(source.includes('visual.title?.first_baseline'));
  assert.ok(source.includes('plan.height * canvas.height'));
  assert.ok(source.includes('labelPlans.find((item) => item.id === series.source)'));
  assert.ok(!source.includes('labelPlans.map((item) => item.id)'));
  assert.ok(source.includes('[...plan.name_lines]'));
  assert.ok(source.includes('endpoint.labelX ?? endpoint.anchorX + endpointLabelGap'));
});

test('series circles use the current endpoint rather than the displaced text and draw no time footer', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  assert.ok(source.includes('series_icons_png[endpoint.source]'));
  assert.ok(source.includes('<image className="series-endpoint-icon" x={endpoint.anchorX - iconSize / 2} y={endpoint.anchorY - iconSize / 2}'));
  assert.ok(source.includes('anchorX + plan.icon_size / 2 + plan.icon_gap'));
  assert.ok(source.includes('<circle cx={cutout.x} cy={cutout.y} r={cutout.radius} fill="black"'));
  assert.ok(source.includes('mask={endpointCutouts.has(linePath.source)'));
  assert.ok(!source.includes('time_axis_label'));
});

test('vertical bars use shared slots, stable category wrapping, and unclamped value gaps', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  assert.ok(source.includes('slotWidth * (resolvedBar?.width_ratio ?? 0.68)'));
  assert.ok(source.includes('resolvedBar?.category_lines[datum.category]'));
  assert.ok(source.includes("dominantBaseline={datum.value < 0 ? 'text-before-edge' : 'text-after-edge'}"));
  assert.ok(source.includes('y - valueLabelGap'));
  assert.equal(source.includes('const safeLabelY = clamp(labelY'), false);
  assert.ok(source.includes('getBarSlotPosition(datum.rankPosition, resolvedBar?.slot_count ?? visibleBars.length)'));
  assert.ok(source.includes('pieColors[stableIndex % pieColors.length]'));
  assert.ok(source.includes('category ?? identifier,'));
});

test('all line paths use the configured width and current dates are larger than ticks', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes('strokeWidth={videoInput.visual_spec?.typography.line_width ?? videoInput.design_profile.line_thickness}'));
  assert.ok(source.includes('typography.current_date_size ?? videoInput.design_profile.axis_label_size * 1.3'));
});

test('every temporal chart centers its current date on the full canvas', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');
  const centeredDateAnchors = source.match(/x=\{canvas\.width \/ 2\}/g) ?? [];

  assert.ok(centeredDateAnchors.length >= 3);
  assert.match(source, /x=\{centerX\} y=\{centerY - donutTextSize \* 0\.57\}>Current/);
  assert.match(source, /x=\{centerX\} y=\{centerY \+ donutTextSize \* 0\.57\}>/);
  assert.equal(source.includes('x={dateBox == null ? plot.x + plot.width / 2'), false);
  assert.equal(source.includes('x={dateBox == null ? lineBounds.x + lineBounds.width / 2'), false);
  assert.equal(source.includes('x={dateBox == null ? centerX'), false);
});

test('bar renderer consumes shared corners, axes, and race slots', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes('selectTopRankedValues(bars, resolvedBar?.race_top_n ?? videoInput.design_profile.bar_race_top_n)'));
  assert.ok(source.includes('resolvedBar?.slot_count ?? visibleBars.length'));
  assert.ok(source.includes('resolvedBar?.corner_radius ?? videoInput.design_profile.bar_corner_radius'));
  assert.ok(source.includes('const showBarAxes = resolvedBar?.show_axes ?? videoInput.design_profile.show_bar_axes'));
  assert.ok(source.includes('getCategoryLabel(videoInput, datum.category)'));
  assert.equal(source.includes('{showBarAxes ? <text fill={axisLabelColor} fontSize={directLabelSize}'), false);
});

test('renderer uses saved label sizes, highlight colors, and an axis-adjacent y title', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes('typography.label_size ?? videoInput.design_profile.line_label_size'));
  assert.ok(source.includes('highlight_visuals.zone_color ?? videoInput.design_profile.accent'));
  assert.ok(source.includes('highlight_visuals.text_color ?? videoInput.design_profile.foreground'));
  assert.ok(source.includes("rotate(-90)"));
  assert.equal(source.includes('sourceAttributionStyle'), false);
});

test('renderer uses shared axis-title bands and centers multiline highlight text over its zone', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes("getVisualBox(videoInput, 'x_axis_title_box')"));
  assert.ok(source.includes("getVisualBox(videoInput, 'y_axis_title_box')"));
  assert.ok(source.includes('layoutHighlightLabels('));
  assert.ok(source.includes('const lineHeight = fontSize * 1.22;'));
  assert.ok(source.includes('const firstBaseline = y - ((resolvedLines.length - 1) * lineHeight) / 2;'));
});

test('line and bar renderers both honor the persisted grid visibility setting', () => {
  const source = readFileSync(fileURLToPath(new URL('./DataReelShort.tsx', import.meta.url)), 'utf8');

  assert.ok(source.includes('const showYGrid = (chartSpec?.axes.show_y_grid ?? true) && videoInput.design_profile.show_grid;'));
  assert.ok(source.includes("const showGrid = showBarAxes && videoInput.design_profile.show_grid && (chartSpec.axes.show_y_grid ?? true);"));
  assert.ok(source.includes('grid-row-${index}'));
});
