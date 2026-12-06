import type {ChartBounds} from './chart-coordinates';
import type {ResolvedChartVisualSpec, VideoInput} from './video-input';

export const chartViewBoxSize = {height: 650, width: 940};

const fallbackPlot: ChartBounds = {x: 150, y: 52, width: 710, height: 508};

export const getResolvedCanvasSize = (videoInput: VideoInput): {height: number; width: number} => (
  videoInput.visual_spec == null
    ? chartViewBoxSize
    : {height: videoInput.visual_spec.canvas.height, width: videoInput.visual_spec.canvas.width}
);

/** Convert the shared normalized plot rectangle to the renderer SVG canvas. */
export const getResolvedPlotBounds = (videoInput: VideoInput): ChartBounds => {
  const visual = videoInput.visual_spec;
  if (visual == null) return fallbackPlot;
  const canvas = getResolvedCanvasSize(videoInput);
  const plot = visual.layout.plot_box;
  return {
    x: plot.x * canvas.width,
    y: plot.y * canvas.height,
    width: plot.width * canvas.width,
    height: plot.height * canvas.height,
  };
};

export const getResolvedSeriesColor = (
  visual: ResolvedChartVisualSpec | null | undefined,
  identifier: string | undefined,
  fallback: string,
): string => visual?.series.find((series) => series.id === identifier)?.color ?? fallback;

export const isFinalDataFrame = (frame: number, videoInput: VideoInput): boolean => {
  const frames = Math.max(1, Math.round((videoInput.data_timeline_seconds ?? videoInput.duration_seconds) * videoInput.fps));
  return frame >= frames - 1;
};

export const getResolvedCurrentDate = (
  videoInput: VideoInput,
  frame: number,
  fallback: string,
): string => isFinalDataFrame(frame, videoInput)
  ? videoInput.visual_spec?.current_date_text ?? fallback
  : fallback;
