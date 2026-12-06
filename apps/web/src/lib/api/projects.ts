import { apiClient } from "./client";
import { apiBaseUrl } from "./config";
import type { components } from "./schema";

export type ProjectRead = components["schemas"]["ProjectReadResponse"];
export type ExportJob = components["schemas"]["ExportJobResponse"];
export type MovementList = components["schemas"]["MovementListResponse"];
export type ResearchHighlightList = components["schemas"]["ResearchHighlightListResponse"];
export type ProjectArtifact = components["schemas"]["ArtifactResponse"];
export type ProjectSummary = components["schemas"]["ProjectSummaryResponse"];

export class ApiRequestError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export async function getProject(projectId: string): Promise<ProjectRead> {
  const { data, error, response } = await apiClient.GET(
    "/v1/projects/{project_id}",
    {
      params: { path: { project_id: projectId } },
      fetchOptions: { cache: "no-store" },
    },
  );
  if (data) {
    return data;
  }

  const detail =
    error && typeof error === "object" && "detail" in error
      ? String(error.detail)
      : "The project could not be loaded.";
  throw new ApiRequestError(detail, response.status);
}

export function listSavedProjects(): Promise<ProjectSummary[]> {
  return requireData(apiClient.GET("/v1/projects", {cache: "no-store"}),
    "Your projects could not be loaded.");
}

export function copySavedDesign(projectId: string, revision: number, sourceId: string, includeVideo: boolean): Promise<ProjectRead> {
  return requireData(apiClient.PUT("/v1/projects/{project_id}/design:copy", {
    params: {path: {project_id: projectId}},
    body: {expected_revision: revision, source_project_id: sourceId, include_video_settings: includeVideo},
  }), "The saved design could not be applied.");
}

export async function updateProjectAiContext(
  projectId: string,
  expectedRevision: number,
  aiContext: string | null,
): Promise<ProjectRead> {
  return requireData(
    apiClient.PUT("/v1/projects/{project_id}/ai-context", {
      params: {path: {project_id: projectId}},
      body: {expected_revision: expectedRevision, ai_context: aiContext},
    }),
    "The AI context could not be saved.",
  );
}

export async function selectProjectSeries(
  projectId: string,
  expectedRevision: number,
  seriesIds: string[],
): Promise<ProjectRead> {
  return requireData(
    apiClient.PUT("/v1/projects/{project_id}/series", {
      params: { path: { project_id: projectId } },
      body: { expected_revision: expectedRevision, series_ids: seriesIds },
    }),
    "The series selection could not be saved.",
  );
}

export async function refreshProjectRecommendations(
  projectId: string,
  expectedRevision: number,
): Promise<ProjectRead> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/recommendations:refresh", {
      params: { path: { project_id: projectId } },
      body: { expected_revision: expectedRevision },
    }),
    "Chart recommendations could not be refreshed.",
  );
}

export async function selectProjectChart(
  projectId: string,
  expectedRevision: number,
  chartType: "line" | "bar" | "pie" | "donut",
): Promise<ProjectRead> {
  return requireData(
    apiClient.PUT("/v1/projects/{project_id}/chart", {
      params: { path: { project_id: projectId } },
      body: { expected_revision: expectedRevision, chart_type: chartType },
    }),
    "The chart selection could not be saved.",
  );
}

export async function createPngPreview(
  projectId: string,
  expectedRevision: number,
): Promise<ExportJob> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/exports", {
      params: { path: { project_id: projectId } },
      body: { expected_revision: expectedRevision, format: "png" },
    }),
    "The preview could not be requested.",
  );
}

export async function createProjectExport(
  projectId: string,
  expectedRevision: number,
  format: "png" | "html" | "mp4",
  signal?: AbortSignal,
): Promise<ExportJob> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/exports", {
      params: { path: { project_id: projectId } },
      body: { expected_revision: expectedRevision, format },
      signal,
    }),
    "The export could not be requested.",
  );
}

export async function getExportJob(jobId: string, signal?: AbortSignal): Promise<ExportJob> {
  return requireData(
    apiClient.GET("/v1/jobs/{job_id}", {
      params: { path: { job_id: jobId } },
      fetchOptions: { cache: "no-store" },
      signal,
    }),
    "Could not check progress. Check your connection and try again.",
  );
}

export async function cancelExportJob(jobId: string): Promise<ExportJob> {
  return requireData(
    apiClient.POST("/v1/jobs/{job_id}:cancel", {
      params: { path: { job_id: jobId } },
    }),
    "The export job could not be cancelled.",
  );
}

export async function getProjectArtifacts(
  projectId: string,
): Promise<ProjectArtifact[]> {
  return requireData(
    apiClient.GET("/v1/projects/{project_id}/artifacts", {
      params: { path: { project_id: projectId } },
      fetchOptions: { cache: "no-store" },
    }),
    "Project artifacts could not be loaded.",
  );
}

export function artifactContentUrl(artifactId: string): string {
  return `${apiBaseUrl()}/v1/artifacts/${encodeURIComponent(artifactId)}/content`;
}

export async function getProjectMovements(projectId: string): Promise<MovementList> {
  return requireData(
    apiClient.GET("/v1/projects/{project_id}/movements", {
      params: { path: { project_id: projectId } },
      fetchOptions: { cache: "no-store" },
    }),
    "Movement candidates could not be loaded.",
  );
}

export async function getProjectResearchHighlights(
  projectId: string,
): Promise<ResearchHighlightList> {
  return requireData(
    apiClient.GET("/v1/projects/{project_id}/research-highlights", {
      params: {path: {project_id: projectId}},
      fetchOptions: {cache: "no-store"},
    }),
    "Research events could not be loaded.",
  );
}

export async function discoverProjectResearchHighlights(
  projectId: string,
  expectedRevision: number,
  scope: "timeframe" | "movements" | "both",
  refresh = false,
  maxResults = 12,
): Promise<ProjectRead> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/research-highlights:discover", {
      signal: AbortSignal.timeout(410_000),
      params: {path: {project_id: projectId}},
      body: {
        expected_revision: expectedRevision,
        scope,
        max_results: maxResults,
        refresh,
      },
    }),
    "Relevant events could not be discovered.",
  );
}

export async function setProjectResearchHighlightSelected(
  projectId: string,
  researchId: string,
  expectedRevision: number,
  selected: boolean,
): Promise<ProjectRead> {
  return requireData(
    apiClient.PATCH("/v1/projects/{project_id}/research-highlights/{research_id}", {
      params: {path: {project_id: projectId, research_id: researchId}},
      body: {expected_revision: expectedRevision, selected},
    }),
    "The research event selection could not be saved.",
  );
}

export async function selectDetectedHighlight(
  projectId: string,
  expectedRevision: number,
  movementId: string,
): Promise<ProjectRead> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/highlights:select-detected", {
      params: { path: { project_id: projectId } },
      body: { expected_revision: expectedRevision, movement_id: movementId },
    }),
    "The detected movement could not be selected.",
  );
}

export async function saveStoryMomentPresentation(
  projectId: string,
  storyMomentId: string,
  payload: components["schemas"]["StoryMomentPresentationRequest"],
): Promise<ProjectRead> {
  return requireData(apiClient.PUT("/v1/projects/{project_id}/story-moments/{story_moment_id}/presentation", {
    params: {path: {project_id: projectId, story_moment_id: storyMomentId}}, body: payload,
  }), "The highlight could not be updated. Check its title, dates and affected series.");
}

export async function saveCustomHighlight(
  projectId: string,
  payload: components["schemas"]["CustomHighlightRequest"],
  highlightId?: string,
): Promise<ProjectRead> {
  return requireData(
    highlightId
      ? apiClient.PUT("/v1/projects/{project_id}/custom-highlights/{highlight_id}", {
        params: {path: {project_id: projectId, highlight_id: highlightId}}, body: payload,
      })
      : apiClient.POST("/v1/projects/{project_id}/custom-highlights", {
        params: {path: {project_id: projectId}}, body: payload,
      }),
    "The custom highlight could not be saved. Check its title and date range.",
  );
}

export async function createManualHighlight(
  projectId: string,
  payload: {
    expected_revision: number;
    series_id: string;
    start_timestamp: string;
    end_timestamp: string;
  },
): Promise<ProjectRead> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/highlights", {
      params: { path: { project_id: projectId } },
      body: payload,
    }),
    "The manual highlight could not be created.",
  );
}

export async function updateProjectHighlight(
  projectId: string,
  highlightId: string,
  payload: {
    expected_revision: number;
    series_id?: string;
    start_timestamp?: string;
    end_timestamp?: string;
    overlay_enabled?: boolean;
    highlight_text?: string;
  },
): Promise<ProjectRead> {
  return requireData(
    apiClient.PATCH("/v1/projects/{project_id}/highlights/{highlight_id}", {
      params: { path: { project_id: projectId, highlight_id: highlightId } },
      body: payload,
    }),
    "The highlight could not be updated.",
  );
}

export async function setHighlightEnabled(
  projectId: string,
  highlightId: string,
  expectedRevision: number,
  enabled: boolean,
): Promise<ProjectRead> {
  if (enabled) {
    return requireData(
      apiClient.POST("/v1/projects/{project_id}/highlights/{highlight_id}:enable", {
        params: { path: { project_id: projectId, highlight_id: highlightId } },
        body: { expected_revision: expectedRevision },
      }),
      "The highlight state could not be updated.",
    );
  }
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/highlights/{highlight_id}:disable", {
      params: { path: { project_id: projectId, highlight_id: highlightId } },
      body: { expected_revision: expectedRevision },
    }),
    "The highlight state could not be updated.",
  );
}

export async function deleteProjectHighlight(
  projectId: string,
  highlightId: string,
  expectedRevision: number,
): Promise<ProjectRead> {
  return requireData(
    apiClient.DELETE("/v1/projects/{project_id}/highlights/{highlight_id}", {
      params: { path: { project_id: projectId, highlight_id: highlightId } },
      body: { expected_revision: expectedRevision },
    }),
    "The highlight could not be deleted.",
  );
}

export async function reorderProjectHighlights(
  projectId: string,
  expectedRevision: number,
  highlightIds: string[],
): Promise<ProjectRead> {
  return requireData(
    apiClient.PUT("/v1/projects/{project_id}/highlights:order", {
      params: { path: { project_id: projectId } },
      body: { expected_revision: expectedRevision, highlight_ids: highlightIds },
    }),
    "The highlight order could not be saved.",
  );
}

export async function setPrimaryProjectHighlight(
  projectId: string,
  expectedRevision: number,
  highlightId: string,
): Promise<ProjectRead> {
  return requireData(
    apiClient.PUT("/v1/projects/{project_id}/highlights:primary", {
      params: { path: { project_id: projectId } },
      body: { expected_revision: expectedRevision, highlight_id: highlightId },
    }),
    "The primary highlight could not be saved.",
  );
}

export async function selectProjectDesign(
  projectId: string,
  expectedRevision: number,
  settings: {
    profile?: "clean" | "dark" | "editorial" | "social" | "minimal";
    aspect_ratio?: "9:16" | "16:9" | "1:1" | "4:5";
    video_duration_seconds?: number;
    video_short_edge?: 720 | 1080;
    fps?: number;
    line_animation_mode?: "full-domain" | "expanding-domain";
    dynamic_axis_scaling?: boolean;
    axis_minimum?: number | null;
    apply_template_typography?: boolean;
    follow_threshold?: number;
    show_grid?: boolean;
    show_axis_titles?: boolean;
    chart_title?: string;
    show_chart_title?: boolean;
    background_color?: string;
    time_axis_mode?: "real" | "compressed" | "adaptive";
    background_gradient?: components["schemas"]["BackgroundGradient"] | null;
    background_image?: components["schemas"]["BackgroundImage"] | null;
    font_family?: components["schemas"]["DesignProfileRequest"]["font_family"];
    text_weight?: 400 | 500 | 600 | 700 | 800 | 900;
    title_size?: number;
    title_color?: string;
    title_weight?: 400 | 500 | 600 | 700 | 800 | 900;
    title_stroke_size?: number;
    title_stroke_color?: string;
    transparent_background?: boolean;
    axis_label_size?: number;
    axis_title_size?: number;
    axis_label_color?: string;
    show_highlight_details?: boolean;
    highlight_enabled?: boolean;
    highlight_text_placement?: "above_plot" | "below_plot";
    highlight_opacity?: number;
    highlight_zone_color?: string;
    highlight_text_color?: string;
    non_highlighted_opacity?: number;
    highlight_fade_in_seconds?: number;
    highlight_fade_out_seconds?: number;
    highlight_minimum_hold_seconds?: number;
    highlight_animation_seconds?: number;
    series_colors?: Record<string, string>;
    series_labels?: Record<string, string>;
    series_icons?: Record<string, components["schemas"]["SeriesIcon"] | null>;
    line_thickness?: number;
    line_label_size?: number;
    line_label_color_mode?: "series" | "custom";
    line_label_color?: string;
    bar_corner_radius?: number;
    bar_orientation?: "horizontal" | "vertical";
    show_bar_axes?: boolean;
    bar_race_enabled?: boolean;
    bar_race_top_n?: number;
    pie_spacing?: number;
    donut_inner_radius?: number;
    data_scale_start?: number | null;
    decimal_places?: "auto" | 0 | 1 | 2 | 3 | 4;
    custom_prefix?: string;
    custom_suffix?: string;
  },
): Promise<ProjectRead> {
  return requireData(
    apiClient.PUT("/v1/projects/{project_id}/design", {
      params: { path: { project_id: projectId } },
      body: { expected_revision: expectedRevision, ...settings },
    }),
    "The design profile could not be saved.",
  );
}

async function responseDetail(response: Response, fallback: string): Promise<string> {
  try {
    const payload = await response.json() as {detail?: string | {detail?: string}};
    if (typeof payload.detail === "string") return payload.detail;
    if (payload.detail && typeof payload.detail.detail === "string") return payload.detail.detail;
  } catch {}
  return fallback;
}

export async function generateProjectText(
  projectId: string,
  expectedRevision: number,
  mode: "fact" | "story",
  highlightId?: string,
): Promise<ProjectRead> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/text-generations", {
      params: { path: { project_id: projectId } },
      body: { expected_revision: expectedRevision, mode, highlight_id: highlightId },
    }),
    "Text could not be generated.",
  );
}

export async function generateStoryMomentAiCopy(
  projectId: string,
  storyMomentId: string,
  expectedRevision: number,
): Promise<ProjectRead> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/story-moments/{story_moment_id}/copy:generate-ai", {
      signal: AbortSignal.timeout(90_000),
      params: {path: {project_id: projectId, story_moment_id: storyMomentId}},
      body: {expected_revision: expectedRevision},
    }),
    "AI titles could not be created. Your current title was kept.",
  );
}

export async function selectStoryMomentCopy(
  projectId: string,
  storyMomentId: string,
  expectedRevision: number,
  optionId: string,
): Promise<ProjectRead> {
  return requireData(
    apiClient.PUT("/v1/projects/{project_id}/story-moments/{story_moment_id}/copy:select", {
      params: {path: {project_id: projectId, story_moment_id: storyMomentId}},
      body: {expected_revision: expectedRevision, option_id: optionId},
    }),
    "The title option could not be selected.",
  );
}

export async function overrideStoryMomentCopy(
  projectId: string,
  storyMomentId: string,
  expectedRevision: number,
  text: string,
): Promise<ProjectRead> {
  return requireData(
    apiClient.PUT("/v1/projects/{project_id}/story-moments/{story_moment_id}/copy", {
      params: {path: {project_id: projectId, story_moment_id: storyMomentId}},
      body: {expected_revision: expectedRevision, text},
    }),
    "The active title could not be saved.",
  );
}

export async function addProjectResearch(
  projectId: string,
  payload: {
    expected_revision: number;
    highlight_id: string;
    title: string;
    source: string;
    source_url: string;
    publication_date: string;
    event_date?: string;
    summary: string;
    confidence: number;
    relationship: "occurred_during" | "occurred_shortly_before" | "possibly_related";
  },
): Promise<ProjectRead> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/research", {
      params: { path: { project_id: projectId } },
      body: payload,
    }),
    "The research context could not be saved.",
  );
}

export async function overrideProjectText(
  projectId: string,
  generationIndex: number,
  expectedRevision: number,
  highlightText: string,
): Promise<ProjectRead> {
  return requireData(
    apiClient.PUT("/v1/projects/{project_id}/text-generations/{generation_index}", {
      params: { path: { project_id: projectId, generation_index: generationIndex } },
      body: { expected_revision: expectedRevision, highlight_text: highlightText },
    }),
    "The text edit could not be saved.",
  );
}

export async function selectProjectTextOption(
  projectId: string,
  generationIndex: number,
  expectedRevision: number,
  optionId: string,
): Promise<ProjectRead> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/text-generations/{generation_index}:select-option", {
      params: { path: { project_id: projectId, generation_index: generationIndex } },
      body: { expected_revision: expectedRevision, option_id: optionId },
    }),
    "The text option could not be selected.",
  );
}

export async function rejectProjectText(
  projectId: string,
  generationIndex: number,
  expectedRevision: number,
): Promise<ProjectRead> {
  return requireData(
    apiClient.DELETE("/v1/projects/{project_id}/text-generations/{generation_index}", {
      params: { path: { project_id: projectId, generation_index: generationIndex } },
      body: { expected_revision: expectedRevision },
    }),
    "The generated text could not be rejected.",
  );
}

export async function restoreProjectTextFallback(
  projectId: string,
  generationIndex: number,
  expectedRevision: number,
): Promise<ProjectRead> {
  return requireData(
    apiClient.POST("/v1/projects/{project_id}/text-generations/{generation_index}:restore-fallback", {
      params: { path: { project_id: projectId, generation_index: generationIndex } },
      body: { expected_revision: expectedRevision },
    }),
    "The deterministic fallback could not be restored.",
  );
}

async function requireData<T>(
  result: Promise<{ data?: T; error?: unknown; response: Response }>,
  fallback: string,
): Promise<T> {
  const { data, error, response } = await result.catch((error: unknown) => {
    const timedOut = error instanceof Error && (error.name === "TimeoutError" || error.name === "AbortError");
    throw new ApiRequestError(timedOut
      ? "The request took too long. Your saved work was kept. Please try again."
      : fallback, timedOut ? 504 : 503);
  });
  if (data) return data;
  const detail =
    error && typeof error === "object" && "detail" in error
      ? String(error.detail)
      : fallback;
  throw new ApiRequestError(detail, response.status);
}
