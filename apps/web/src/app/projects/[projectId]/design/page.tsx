"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";

import { WorkspaceHeader } from "@/components/WorkspaceHeader";
import { InfoTooltip } from "@/components/InfoTooltip";
import { LoadingStatus } from "@/components/LoadingStatus";
import { ColorControl } from "@/components/ColorControl";
import { BackgroundGradientControl } from "@/components/BackgroundGradientControl";
import { BackgroundImageControl } from "@/components/BackgroundImageControl";
import { SeriesIconControl } from "@/components/SeriesIconControl";
import {PlanUpgrade, type UpgradeNeed} from "@/components/PlanUpgrade";
import {useAccountUsage} from "@/lib/api/usage";
import {flushPendingTextUpdates, useDebouncedTextUpdates} from "@/lib/useDebouncedTextUpdates";

import {
  ApiRequestError,
  artifactContentUrl,
  cancelExportJob,
  copySavedDesign,
  createProjectExport,
  getExportJob,
  getProject,
  getProjectArtifacts,
  listSavedProjects,
  selectProjectDesign,
  type ExportJob,
  type ProjectArtifact,
  type ProjectRead,
  type ProjectSummary,
} from "@/lib/api/projects";

type DesignName = "clean" | "dark" | "editorial" | "social" | "minimal";
type ExportFormat = "png" | "html" | "mp4";
type ChartType = "line" | "vertical_bar" | "horizontal_bar" | "pie" | "donut" | undefined;

const profiles: Array<{ name: DesignName; label: string; description: string }> = [
  { name: "clean", label: "Modern clean", description: "Clear Barlow typography and restrained teal." },
  { name: "dark", label: "Dark cinematic", description: "Condensed headlines and luminous contrast." },
  { name: "editorial", label: "Elegant editorial", description: "Spectral serif with warm editorial accents." },
  { name: "social", label: "Bold social", description: "Heavy display type and vivid coral." },
  { name: "minimal", label: "Technical minimal", description: "Monospaced type and precise square geometry." },
];

const defaultSeriesColors = ["#075b63", "#e55d3a", "#1f7a8c", "#7d5ba6"];
const previewWaitLimitMs = 45_000;
const chartFonts = ["Arial", "Georgia", "Barlow", "Barlow Condensed", "Spectral", "Crimson Text", "Space Mono", "Archivo Black", "Anton", "Bree Serif"] as const;

export default function DesignWorkspacePage() {
  const [includeTemplateTypography, setIncludeTemplateTypography] = useState(false);
  const [designSources, setDesignSources] = useState<ProjectSummary[] | null>(null);
  const [sourceId, setSourceId] = useState("");
  const [copyVideoSettings, setCopyVideoSettings] = useState(false);
  const [copyStatus, setCopyStatus] = useState("");
  const [copyBusy, setCopyBusy] = useState(false);
  const [axisMinimumMode, setAxisMinimumMode] = useState<"auto" | "custom" | null>(null);
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const router = useRouter();
  const [project, setProject] = useState<ProjectRead | null>(null);
  const [artifacts, setArtifacts] = useState<ProjectArtifact[]>([]);
  const [job, setJob] = useState<ExportJob | null>(null);
  const {usage} = useAccountUsage(`${project?.revision ?? 0}:${job?.status ?? ""}`);
  const [format, setFormat] = useState<ExportFormat>("mp4");
  const [exportView, setExportView] = useState(false);
  const [exportRequested, setExportRequested] = useState(false);
  const exportSubmission = useRef(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const previewSequence = useRef(0);
  const jobSequence = useRef(0);
  const previewTimer = useRef<number | null>(null);
  const projectRef = useRef<ProjectRead | null>(null);
  const saveQueue = useRef<Promise<unknown>>(Promise.resolve());
  projectRef.current = project;
  const [dataScaleDraft, setDataScaleDraft] = useState("");
  const [dynamicAxisDraft, setDynamicAxisDraft] = useState(true);
  const [pending, setPending] = useState(false);
  const [activeOperation, setActiveOperation] = useState<"save" | "preview" | "export" | "cancel" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exportStatus, setExportStatus] = useState<string | null>(null);
  const [status, setStatus] = useState("Loading design settings...");
  const textUpdates = useDebouncedTextUpdates(`design:${projectId}`, async (updates) => {
    if (!projectRef.current) return false;
    const settings: Parameters<typeof selectProjectDesign>[2] = {};
    for (const [key, value] of Object.entries(updates)) {
      if (key.startsWith("series:")) settings.series_labels = {...settings.series_labels, [key.slice(7)]: value};
      else if (key === "chart_title") settings.chart_title = value;
      else if (key === "custom_prefix") settings.custom_prefix = value;
      else if (key === "custom_suffix") settings.custom_suffix = value;
    }
    return saveDesignSettings(settings);
  });
  const titleDraft = textUpdates.drafts.chart_title ?? project?.project.design_profile.chart_title ?? "";
  const labelDrafts = Object.fromEntries(Object.entries(textUpdates.drafts).filter(([key]) => key.startsWith("series:")).map(([key, value]) => [key.slice(7), value]));

  useEffect(() => { void load(); }, [projectId]);
  useEffect(() => {
    const update = () => setExportView(window.location.hash === "#export");
    update();
    window.addEventListener("hashchange", update);
    window.addEventListener("popstate", update);
    return () => {
      window.removeEventListener("hashchange", update);
      window.removeEventListener("popstate", update);
    };
  }, [projectId]);
  useEffect(() => {
    if (!project) return;
    const targetId = exportView ? "export" : "design-title";
    if (window.location.hash !== `#${targetId}`) return;
    // A cross-page fragment can arrive before the project/section has mounted.
    const frame = requestAnimationFrame(() => {
      const target = document.getElementById(targetId);
      target?.scrollIntoView({block: "start"});
      target?.focus({preventScroll: true});
    });
    return () => cancelAnimationFrame(frame);
  }, [exportView, Boolean(project)]);
  useEffect(() => {
    if (project) localStorage.setItem(`datareel:export-format:${projectId}`, format);
  }, [format, Boolean(project), projectId]);
  useEffect(() => {
    if (project) setDynamicAxisDraft(project.project.design_profile.dynamic_axis_scaling ?? true);
  }, [project?.project.design_profile.dynamic_axis_scaling]);
  useEffect(() => () => {
    if (previewTimer.current !== null) window.clearTimeout(previewTimer.current);
  }, []);
  useEffect(() => {
    if (project) {
      setDataScaleDraft(
        project.project.design_profile.data_scale_start?.toString() ?? "",
      );
    }
  }, [project?.project.design_profile.data_scale_start]);

  async function load() {
    try {
      const [nextProject, nextArtifacts] = await Promise.all([
        getProject(projectId),
        getProjectArtifacts(projectId),
      ]);
      setProject(nextProject);
      projectRef.current = nextProject;
      setArtifacts(nextArtifacts);
      const savedFormat = localStorage.getItem(`datareel:export-format:${projectId}`);
      const preferred = savedFormat === "png" || savedFormat === "html" ? savedFormat : "mp4";
      setFormat(preferred === "mp4" && nextProject.project.design_profile.transparent_background ? "png" : preferred);
      const candidates = nextArtifacts.filter(
        (artifact) => artifact.format === "png" && artifact.project_revision === nextProject.revision,
      );
      const preview = candidates.find((artifact) => artifact.current_renderer !== false);
      if (preview) {
        setPreviewUrl(`${artifactContentUrl(preview.artifact_id)}?v=${preview.created_at}`);
        setStatus("Preview ready.");
      } else if (nextProject.project.chart_spec) {
        const savedPreview = candidates[0];
        if (savedPreview) setPreviewUrl(artifactContentUrl(savedPreview.artifact_id));
        schedulePreview(nextProject, 0);
      } else {
        setStatus("Choose a chart to create a preview.");
      }
    } catch (reason) {
      setError(messageFor(reason));
      setStatus("");
    }
  }

  async function saveDesignSettings(settings: Parameters<typeof selectProjectDesign>[2]) {
    return saveDesign((revision) => selectProjectDesign(projectId, revision, settings));
  }

  async function saveDesign(operation: (revision: number) => Promise<ProjectRead>) {
    // Invalidate the old preview as soon as a save is queued, not only after
    // its response. Otherwise its timer can submit an obsolete revision.
    if (previewTimer.current !== null) window.clearTimeout(previewTimer.current);
    previewTimer.current = null;
    previewSequence.current += 1;
    return enqueueProjectRequest(() => commitDesignSettings(operation));
  }

  function enqueueProjectRequest<T>(action: () => Promise<T>): Promise<T> {
    const operation = saveQueue.current.then(action);
    saveQueue.current = operation.catch(() => undefined);
    return operation;
  }

  async function commitDesignSettings(operation: (revision: number) => Promise<ProjectRead>): Promise<boolean> {
    const current = projectRef.current;
    if (!current) return false;
    setPending(true);
    setActiveOperation("save");
    setError(null);
    setExportError(null);
    setExportStatus(null);
    try {
      const saved = await operation(current.revision);
      projectRef.current = saved;
      setProject(saved);
      router.refresh();
      schedulePreview(saved);
      return true;
    } catch (reason) {
      setError(messageFor(reason));
      return false;
    } finally {
      setPending(false);
      setActiveOperation(null);
    }
  }

  async function loadDesignSources() {
    setCopyStatus("Loading projects...");
    try {
      setDesignSources((await listSavedProjects()).filter(item => item.project_id !== projectId));
      setCopyStatus("");
    } catch (reason) {
      setCopyStatus(messageFor(reason));
    }
  }

  async function applyProjectDesign() {
    if (!sourceId || copyBusy) return;
    setCopyBusy(true);
    setCopyStatus("");
    try {
      if (!await flushPendingTextUpdates()) {
        setCopyStatus("Correct your pending edits before applying a design.");
        return;
      }
      if (await saveDesign(revision => copySavedDesign(projectId, revision, sourceId, copyVideoSettings))) {
        if (projectRef.current?.project.design_profile.transparent_background && format === "mp4") setFormat("png");
        setCopyStatus("Design applied.");
      }
    } finally {
      setCopyBusy(false);
    }
  }

  function schedulePreview(saved: ProjectRead, debounceMs = 350) {
    if (previewTimer.current !== null) window.clearTimeout(previewTimer.current);
    const sequence = ++previewSequence.current;
    setStatus("Saved. Updating preview...");
    previewTimer.current = window.setTimeout(() => {
      previewTimer.current = null;
      void startJob("png", true, saved, sequence);
    }, debounceMs);
  }

  function applyDataScale() {
    const value = Number(dataScaleDraft);
    if (!Number.isFinite(value) || value <= 0) {
      setError("Enter a data scaling value greater than zero.");
      return;
    }
    void saveDesignSettings({ data_scale_start: value });
  }

  async function changeDynamicAxis(value: boolean) {
    setDynamicAxisDraft(value);
    if (!await saveDesignSettings({dynamic_axis_scaling: value})) {
      setDynamicAxisDraft(projectRef.current?.project.design_profile.dynamic_axis_scaling ?? true);
    }
  }

  function resetDataScale() {
    setDataScaleDraft("");
    void saveDesignSettings({ data_scale_start: null });
  }

  function scheduleTitleSave(value: string) {
    if (previewTimer.current !== null) window.clearTimeout(previewTimer.current);
    textUpdates.update("chart_title", value);
  }

  function flushTitleSave() {
    void textUpdates.flush();
  }

  function scheduleLineLabelSave(seriesId: string, value: string) {
    const normalized = normalizeLineBreaks(value);
    if (previewTimer.current !== null) window.clearTimeout(previewTimer.current);
    textUpdates.update(`series:${seriesId}`, normalized);
  }

  function flushLineLabelSave(_seriesId: string, _savedValue: string) {
    void textUpdates.flush();
  }

  async function startJob(
    requestedFormat: ExportFormat,
    preview = false,
    target = project,
    sequence?: number,
    existing?: ExportJob,
  ) {
    if (preview) return executeJob(requestedFormat, true, target, sequence);
    if (exportSubmission.current) return;
    exportSubmission.current = true;
    setExportRequested(true);
    setFormat(requestedFormat);
    try {
      await executeJob(requestedFormat, false, target, sequence, existing);
    } finally {
      exportSubmission.current = false;
      setExportRequested(false);
    }
  }

  async function executeJob(
    requestedFormat: ExportFormat,
    preview = false,
    target = project,
    sequence?: number,
    existing?: ExportJob,
  ) {
    const updateError = preview ? setPreviewError : setExportError;
    const updateStatus = preview ? setStatus : setExportStatus;
    if (!preview) {
      if (!await flushPendingTextUpdates()) return;
      await saveQueue.current;
      target = projectRef.current;
    }
    if (!target?.project.chart_spec) {
      updateError("Select a compatible chart before requesting a preview or export.");
      return;
    }
    if (!preview && requestedFormat === "mp4" && target.project.design_profile.transparent_background) {
      updateError("Turn off transparency to export MP4, or choose PNG or HTML.");
      return;
    }
    if (!preview) {
      if (previewTimer.current !== null) window.clearTimeout(previewTimer.current);
      previewTimer.current = null;
      previewSequence.current += 1;
      setStatus((previous) => previous === "Preview ready." ? previous : "");
    }
    const operation = ++jobSequence.current;
    const isCurrent = () => operation === jobSequence.current
      && (!preview || sequence === previewSequence.current);
    setPending(true);
    setActiveOperation(preview ? "preview" : "export");
    updateError(null);
    try {
      // Serialize submission (not rendering/polling) with revision mutations.
      // A preview already in flight must finish submission before another save.
      const created = existing ?? await enqueueProjectRequest(async () => {
        if (preview && (
          sequence !== previewSequence.current
          || target.revision !== projectRef.current?.revision
        )) return null;
        const current = preview ? target : projectRef.current;
        if (!current) return null;
        return createProjectExport(projectId, current.revision, requestedFormat,
          preview ? AbortSignal.timeout(15_000) : undefined);
      });
      if (!created) return;
      if (!isCurrent()) return;
      if (!preview) setJob(created);
      updateStatus(`${preview ? "Preview" : requestedFormat.toUpperCase()} job queued...`);
      const completed = await waitForJob(created, operation, preview, sequence);
      if (!isCurrent()) return;
      if (completed.status !== "succeeded" || !completed.artifact_id) {
        if (preview) updateError(completed.error_message ?? "The preview could not be updated. Try Refresh preview.");
        else setJob(completed);
        updateStatus("");
        return;
      }
      const nextArtifacts = await getProjectArtifacts(projectId);
      if (!isCurrent()) return;
      updateError(null);
      setArtifacts(nextArtifacts);
      if (preview) setPreviewUrl(`${artifactContentUrl(completed.artifact_id)}?v=${Date.now()}`);
      updateStatus(preview ? "Preview ready." : `${requestedFormat.toUpperCase()} export complete.`);
    } catch (reason) {
      if (!isCurrent()) return;
      updateError(preview && reason instanceof DOMException && reason.name === "TimeoutError"
        ? "The preview request timed out. Refresh preview to try again."
        : messageFor(reason));
      updateStatus("");
    } finally {
      if (isCurrent()) {
        setPending(false);
        setActiveOperation(null);
      }
    }
  }

  async function waitForJob(
    initial: ExportJob,
    operation: number,
    preview: boolean,
    sequence?: number,
  ): Promise<ExportJob> {
    let current = initial;
    const started = Date.now();
    while (current.status === "queued" || current.status === "running") {
      await delay(700);
      if (operation !== jobSequence.current || (preview && sequence !== previewSequence.current)) return current;
      const remaining = previewWaitLimitMs - (Date.now() - started);
      if (preview && remaining <= 0) {
        throw new Error(current.status === "queued"
          ? "Preview is still queued. Check that the preview worker is running the current version, then refresh."
          : "Preview is taking longer than expected. Refresh preview to check again.");
      }
      current = await getExportJob(current.job_id,
        preview ? AbortSignal.timeout(remaining) : undefined);
      if (operation !== jobSequence.current || (preview && sequence !== previewSequence.current)) return current;
      if (!preview) setJob(current);
      const elapsed = Math.round((Date.now() - started) / 1000);
      const label = preview ? "preview" : "export";
      (preview ? setStatus : setExportStatus)(`${current.status === "queued" ? `${label} job queued...` : `Rendering ${label}...`} ${elapsed}s elapsed.`);
    }
    return current;
  }

  async function cancelCurrentJob() {
    if (!job || job.status !== "queued") return;
    const operation = jobSequence.current;
    setPending(true);
    setActiveOperation("cancel");
    try {
      const cancelled = await cancelExportJob(job.job_id);
      jobSequence.current += 1;
      setJob(cancelled);
      setExportStatus("Export job cancelled.");
    } catch (reason) {
      setExportError(messageFor(reason));
    } finally {
      // A rejected cancel must not turn off progress for the still-running job.
      const stillExporting = exportSubmission.current && operation === jobSequence.current;
      setPending(stillExporting);
      setActiveOperation(stillExporting ? "export" : null);
    }
  }

  if (error && !project) return <section className="page-shell error-state"><h1>Design unavailable</h1><p>{error}</p></section>;
  if (!project) return <section className="page-shell"><LoadingStatus label="Loading your chart settings..." /></section>;

  const design = project.project.design_profile;
  const controlsBusy = exportRequested || activeOperation === "save" || activeOperation === "export" || activeOperation === "cancel";
  const jobUnfinished = job?.status === "queued" || job?.status === "running";
  const previewState = Object.keys(textUpdates.drafts).length ? "Unsaved text changes"
    : activeOperation === "save" ? "Saving changes..."
    : activeOperation === "preview" || status.startsWith("Saved.") ? "Updating preview..."
    : status === "Preview ready." ? "Up to date"
    : previewUrl ? "Saved preview" : project.project.chart_spec ? "Preview not ready" : "Choose a chart";
  const highlightVisuals = design.highlight_visuals ?? { zone_color: null, text_color: null, animation_duration_seconds: 3 };
  const chartType = project.project.chart_spec?.chart_type as ChartType;
  const isLine = chartType === "line";
  const isBar = chartType === "vertical_bar" || chartType === "horizontal_bar";
  const isPie = chartType === "pie" || chartType === "donut";
  const exportSettings = project.project.export_settings ?? {
    aspect_ratio: "9:16" as const,
    video_duration_seconds: 30,
    fps: 30,
    width: 1080,
    height: 1920,
  };
  const exportWidth = exportSettings.width ?? 1080;
  const exportHeight = exportSettings.height ?? 1920;
  const currentShortEdge = Math.min(exportWidth, exportHeight);
  const currentLongEdge = Math.max(exportWidth, exportHeight);
  const aspectLongEdge = exportSettings.aspect_ratio === "1:1" ? 1 : exportSettings.aspect_ratio === "4:5" ? 1.25 : 16 / 9;
  const compatibleResolution = usage && [1080, 720].find((edge) =>
    edge <= usage.video.short_edge && edge * aspectLongEdge <= usage.video.long_edge);
  const resolutionOverPlan = !!usage && (currentShortEdge > usage.video.short_edge || currentLongEdge > usage.video.long_edge);
  const videoOverPlan = format === "mp4" && usage != null && (
    resolutionOverPlan
    || exportSettings.fps > usage.video.fps
    || exportSettings.video_duration_seconds > usage.video.duration
  );
  const allowance = usage?.usage[format];
  const upgradeNeeds: UpgradeNeed[] = [];
  if (usage?.plan === "free" && !usage.suspended && usage.render_enabled) {
    if (allowance?.remaining === 0) upgradeNeeds.push({kind: "allowance", key: format, currentLimit: allowance.limit});
    if (format === "mp4") {
      if (usage.video.watermark) upgradeNeeds.push({kind: "watermark"});
      if (videoOverPlan || usage.video.short_edge < 1080 || usage.video.long_edge < 1080 * aspectLongEdge) {
        upgradeNeeds.push({kind: "video",
          shortEdge: videoOverPlan ? currentShortEdge : 1080,
          longEdge: videoOverPlan ? currentLongEdge : Math.round(1080 * aspectLongEdge),
          seconds: exportSettings.video_duration_seconds, fps: exportSettings.fps,
        });
      }
    }
  }
  const activeBarOrientation = design.bar_orientation ?? (chartType === "horizontal_bar" ? "horizontal" : "vertical");
  const hasTemporalCategories = (project.project.chart_spec?.category_timeline?.length ?? 0) > 0;
  const hasTemporalData = (project.project.selected_series ?? []).some(
    (series) => series.points.length > 0,
  );
  const colorTargets = (project.project.selected_series?.length
    ? project.project.selected_series.map((series) => ({ id: series.source, label: series.label }))
    : isBar
      ? (project.project.chart_spec?.bar_data ?? []).map((item) => ({ id: item.category, label: item.category }))
      : isPie
        ? (project.project.chart_spec?.slice_data ?? []).map((item) => ({ id: item.category, label: item.category }))
        : []);
  const downloadArtifacts = [...artifacts].sort((a, b) => b.created_at.localeCompare(a.created_at) || a.artifact_id.localeCompare(b.artifact_id));
  const visibleError = exportView ? exportError ?? error : error;

  return (
    <section className={`page-shell design-workspace design-phase5${exportView ? " export-phase6" : ""}`}>
      <WorkspaceHeader eyebrow={exportView ? "Step 5: Export" : "Step 4: Design"} title={exportView ? "Export your chart" : "Shape your chart"} description={exportView ? "Choose a format, check the final appearance, then download." : "Make it yours, check the preview, then export."} help="Your saved design is used for every export." />
      <div className="design-page-actions">{exportView ? <><a href="#design-title">Back to design</a><button className="text-action" type="button" onClick={() => document.getElementById("design-preview")?.scrollIntoView({block: "start"})}>View preview</button></> : <><a href="#design-preview">Preview</a><a className="command-link" href="#export">Continue to export</a></>}</div>
      {visibleError ? <p className="inline-error" role="alert">{visibleError}</p> : null}
      {project.project.highlight_schedule_warnings?.length ? <p className="inline-warning" role="status">{project.project.highlight_schedule_warnings[0]}</p> : null}
      <div className="design-editor-layout">
        <div className="design-editor-controls">
          <div className="design-settings" hidden={exportView}>
          <details className="design-section" onToggle={event => {
            if (event.currentTarget.open && designSources === null) void loadDesignSources();
          }}>
            <summary>Reuse a project design</summary>
            <div className="design-control-grid">
              <label className="field"><span>Copy from project</span>
                <select value={sourceId} disabled={controlsBusy || copyBusy || !designSources?.length}
                  onChange={event => {setSourceId(event.target.value); setCopyStatus("");}}>
                  <option value="">Choose a saved project</option>
                  {designSources?.map(item => <option value={item.project_id} key={item.project_id}>
                    {item.title} ({new Date(item.updated_at).toLocaleDateString()})
                  </option>)}
                </select>
              </label>
              <label className="toggle-field"><input type="checkbox" checked={copyVideoSettings}
                disabled={controlsBusy || copyBusy} onChange={event => setCopyVideoSettings(event.target.checked)} />
                Also copy video size, duration and FPS
              </label>
            </div>
            <p className="hint">Keeps this project's data, titles, highlights and uploaded images. Custom colors follow chart order.</p>
            {designSources?.length === 0 ? <p className="hint">No other saved projects yet.</p> : null}
            <button type="button" className="secondary-action" disabled={controlsBusy || copyBusy || !sourceId}
              onClick={() => void applyProjectDesign()}>Apply saved design</button>
            {copyStatus ? <p role="status" className="save-status">{copyStatus}</p> : null}
          </details>
          <section className="design-section" id="design-title" tabIndex={-1} aria-labelledby="design-title-heading"><h2 id="design-title-heading">Title and text</h2><div className="design-control-grid">
            <label className="field chart-title-field"><span>Chart title</span><textarea aria-label="Chart title" value={titleDraft} maxLength={240} rows={2} onBlur={flushTitleSave} onChange={(event) => scheduleTitleSave(event.target.value)} placeholder="A clear chart headline" /></label>
<label className="field"><span>Font</span><select aria-label="Font" value={design.font_family} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({font_family: event.target.value as typeof chartFonts[number]})}>{chartFonts.map((font) => <option key={font} value={font}>{font}</option>)}{!chartFonts.some((font) => font === design.font_family) ? <option value={design.font_family}>{design.font_family} (legacy)</option> : null}</select></label>
<label className="field"><span>Title boldness</span><select aria-label="Title boldness" value={design.title_weight ?? 800} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({title_weight: Number(event.target.value) as 400 | 500 | 600 | 700 | 800 | 900})}><option value={400}>Light</option><option value={500}>Medium</option><option value={600}>Semibold</option><option value={700}>Bold</option><option value={800}>Extra bold</option><option value={900}>Black</option></select></label>
            <label className="field"><span>Chart text boldness</span><select aria-label="Chart text boldness" value={design.text_weight ?? 700} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({text_weight: Number(event.target.value) as 400 | 500 | 600 | 700 | 800 | 900})}><option value={400}>Light</option><option value={500}>Medium</option><option value={600}>Semibold</option><option value={700}>Bold</option><option value={800}>Extra bold</option><option value={900}>Black</option></select></label>
            <SliderControl ariaLabel="Title size" disabled={controlsBusy} label="Title size" max={140} min={24} onCommit={(value) => saveDesignSettings({title_size: value})} value={design.title_size ?? 70} />
<ColorControl disabled={controlsBusy} label="Title color" value={design.title_color ?? design.foreground} onCommit={(value) => saveDesignSettings({title_color: value})} />
<SliderControl ariaLabel="Title border size" disabled={controlsBusy} label="Title border size" max={12} min={0} onCommit={(value) => saveDesignSettings({title_stroke_size: value})} step={0.5} value={design.title_stroke_size ?? 0} />
<ColorControl disabled={controlsBusy} label="Title border color" value={design.title_stroke_color ?? design.background} onCommit={(value) => saveDesignSettings({title_stroke_color: value})} />
          </div></section>
          <section className="design-section design-profiles">
        <h2>Style profile</h2>
        <label className="checkbox-row" style={{display: "flex", alignItems: "center", gap: 8, marginBottom: 16}}><input type="checkbox" checked={includeTemplateTypography} onChange={(event) => setIncludeTemplateTypography(event.target.checked)} />Include template fonts, text sizes and mark styling</label>
        <div className="profile-grid">
          {profiles.map((profile) => (
            <button key={profile.name} type="button" aria-pressed={design.name === profile.name} className={design.name === profile.name ? "design-profile selected-profile" : "design-profile"} disabled={controlsBusy} onClick={() => void saveDesignSettings({ profile: profile.name, apply_template_typography: includeTemplateTypography })}>
              <svg viewBox="0 0 180 64" aria-hidden="true" style={{width: "100%", height: 64, background: profileColor(profile.name, "background")}}><path d="M12 52H168M12 12V52" stroke={profileColor(profile.name, "foreground")} opacity="0.3" fill="none" /><polyline points="12,44 48,30 84,38 120,18 166,10" fill="none" stroke={profileColor(profile.name, "accent")} strokeWidth={profile.name === "social" ? 5 : 3} /><polyline points="12,48 48,42 84,40 120,34 166,28" fill="none" stroke={profileColor(profile.name, "foreground")} strokeWidth="2" /></svg>
              <span className="profile-swatches"><i style={{ background: profileColor(profile.name, "background") }} /><i style={{ background: profileColor(profile.name, "foreground") }} /><i style={{ background: profileColor(profile.name, "accent") }} /></span>
              <strong>{profile.label}</strong><small>{profile.description}</small>
            </button>
          ))}
        </div>
      </section>
          <section className="design-section"><h2>Background</h2><div className="design-control-grid">
<ColorControl disabled={controlsBusy} label="Background color" value={design.background} onCommit={(value) => saveDesignSettings({background_color: value})} />
          </div><BackgroundGradientControl key={`gradient:${JSON.stringify(design.background_gradient ?? null)}`}
            value={design.background_gradient} base={design.background}
            disabled={controlsBusy || !!design.transparent_background}
            onSave={(value) => void saveDesignSettings({background_gradient: value})} />
            <BackgroundImageControl key={`image:${JSON.stringify(design.background_image ?? null)}`}
              projectId={projectId} value={design.background_image}
              disabled={controlsBusy || !!design.transparent_background}
              onSave={(value) => saveDesignSettings({background_image: value})} />
          </section>
          <section className="design-section series-design-section"><h2>Series labels and colors</h2><div className="series-style-grid">
          {colorTargets.map((target, index) => (
            <div className="field series-style-card" key={target.id}><span>{target.label}</span><div className="label-color-controls"><label><span className="sr-only">{target.label} display name</span><textarea aria-label={`${target.label} display name`} value={labelDrafts[target.id] ?? design.series_styles?.[target.id]?.display_name ?? target.label} maxLength={120} rows={2} onBlur={() => flushLineLabelSave(target.id, design.series_styles?.[target.id]?.display_name ?? target.label)} onChange={(event) => scheduleLineLabelSave(target.id, event.target.value)} /></label><ColorControl disabled={controlsBusy} label={`${target.label} color`} showLabel={false} value={design.series_styles?.[target.id]?.color ?? seriesColor(index, design.accent)} onCommit={(value) => saveDesignSettings({series_colors: {[target.id]: value}})} /></div>
              {isLine ? <SeriesIconControl key={JSON.stringify(design.series_styles?.[target.id]?.icon ?? null)}
                projectId={projectId} label={target.label} disabled={controlsBusy}
                value={design.series_styles?.[target.id]?.icon}
                onSave={(icon) => saveDesignSettings({series_icons: {[target.id]: icon}})} /> : null}
            </div>
          ))}
          </div></section>
          <section className="design-section"><h2>Values</h2><div className="design-control-grid"><label className="field"><span>Decimal places</span><select value={design.value_format?.decimal_places ?? "auto"} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({ decimal_places: event.target.value === "auto" ? "auto" : Number(event.target.value) as 0 | 1 | 2 | 3 | 4 })}><option value="auto">Auto</option><option value="0">0</option><option value="1">1</option><option value="2">2</option><option value="3">3</option><option value="4">4</option></select></label>
{hasTemporalData ? <div className="field-with-info"><label className="field"><span>Data scaling</span><div className="data-scale-control"><input aria-label="Data scaling start value" type="number" min="0" step="any" value={dataScaleDraft} disabled={controlsBusy} placeholder="Original values" onKeyDown={(event) => { if (event.key === "Enter") applyDataScale(); }} onChange={(event) => setDataScaleDraft(event.target.value)} /><button className="secondary-action" type="button" disabled={pending || !dataScaleDraft} onClick={applyDataScale}>Apply</button>{design.data_scale_start != null ? <button className="text-action" type="button" disabled={controlsBusy} onClick={resetDataScale}>Reset</button> : null}</div></label><InfoTooltip label="Data scaling help" content="Rebase every series to the same display start value. For example, 1 to 2.4 becomes 1,000 to 2,400 when the start is 1,000. Source data and highlight facts stay unchanged." /></div> : null}</div></section>
          {(isLine || isBar) ? <section className="design-section"><h2>Animation and chart settings <InfoTooltip label="Chart settings help" content={isLine ? "Adjust the line, labels, and timeline." : "Choose bar direction and how values move over time."} /></h2><div className="design-control-grid">
        {(isLine || isBar) ? <div className="design-control-grid" style={{gridColumn: "1 / -1"}}><label className="field"><span>{isBar && activeBarOrientation === "horizontal" ? "X-axis minimum" : "Y-axis minimum"}</span><select aria-label="Value-axis minimum mode" value={axisMinimumMode ?? (design.axis_minimum == null ? "auto" : "custom")} disabled={controlsBusy} onChange={(event) => {setAxisMinimumMode(event.target.value as "auto" | "custom"); if (event.target.value === "auto") void saveDesignSettings({axis_minimum: null});}}><option value="auto">Automatic</option><option value="custom">Custom</option></select></label>{(axisMinimumMode ?? (design.axis_minimum == null ? "auto" : "custom")) === "custom" ? <label className="field"><span>Custom minimum</span><input key={design.axis_minimum} type="number" required step="any" defaultValue={design.axis_minimum ?? ""} disabled={controlsBusy} onBlur={(event) => {if (event.currentTarget.checkValidity() && event.currentTarget.value !== "") void saveDesignSettings({axis_minimum: Number(event.currentTarget.value)});}} /></label> : null}</div> : null}
{hasTemporalData ? <SettingToggle label="Dynamic value axis" help="Starts the value axis near the current highest value and expands as new highs appear. Turn off to show the full value range throughout the video."><input type="checkbox" checked={dynamicAxisDraft} disabled={controlsBusy} onChange={(event) => void changeDynamicAxis(event.target.checked)} /></SettingToggle> : null}
{isLine ? <SettingField label="Line animation" help="Static timeline keeps the full date range visible. Follow and expand lets the timeline grow as the line is revealed."><select value={design.line_animation_mode} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({ line_animation_mode: event.target.value as "full-domain" | "expanding-domain" })}><option value="full-domain">Static timeline</option><option value="expanding-domain">Follow and expand</option></select></SettingField> : null}
{isBar ? <SettingField label="Bar orientation" help="Horizontal bars suit long category names; vertical bars work well for shorter comparisons."><select value={activeBarOrientation} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({ bar_orientation: event.target.value as "horizontal" | "vertical" })}><option value="vertical">Vertical</option><option value="horizontal">Horizontal</option></select></SettingField> : null}
{isBar && hasTemporalCategories ? <SettingToggle label="Bar chart race" help="Reorders bars as their values change over time, making overtakes easy to follow."><input type="checkbox" checked={design.bar_race_enabled ?? true} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({ bar_race_enabled: event.target.checked })} /></SettingToggle> : null}
{isBar && hasTemporalCategories && design.bar_race_enabled ? <SettingField label="Bars shown" help="Show only the top N bars at each moment. Categories can enter or leave as their rank changes."><input aria-label="Bars shown in race" type="number" min={1} max={20} value={design.bar_race_top_n ?? 5} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({ bar_race_top_n: Number(event.target.value) })} /></SettingField> : null}
          </div></section> : null}
          <details className="advanced-settings design-section">
            <summary>More chart controls</summary>
            <p className="hint">Axes, labels and highlight appearance. <InfoTooltip label="Responsive sizing help" content="The chart makes room for titles, axes, and labels automatically." /></p>
            <div className="advanced-control-group"><h3>Visibility</h3><div className="toggle-control-grid">
          {(isLine || isBar) ? <label className="toggle-field"><input type="checkbox" checked={design.show_grid} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({ show_grid: event.target.checked })} /> Show horizontal grid lines</label> : null}
          {(isLine || isBar) ? <SettingToggle label="Show axis titles" help="Shows the names of the horizontal and vertical measures."><input type="checkbox" checked={design.show_axis_titles} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({ show_axis_titles: event.target.checked })} /></SettingToggle> : null}
          {isBar ? <SettingToggle label="Show bar axes" help="Shows or hides the axis lines and numeric tick labels. Category names remain visible."><input type="checkbox" checked={design.show_bar_axes ?? false} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({ show_bar_axes: event.target.checked })} /></SettingToggle> : null}
          <label className="toggle-field"><input type="checkbox" checked={design.show_chart_title} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({ show_chart_title: event.target.checked })} /> Show chart title</label>
          </div></div>
            <div className="advanced-control-group"><h3>Axis and text</h3><div className="design-control-grid">

          {isLine ? <SliderControl ariaLabel="Line thickness" disabled={controlsBusy} label="Line thickness" max={16} min={1} onCommit={(value) => saveDesignSettings({ line_thickness: value })} step={0.5} value={design.line_thickness} /> : null}
          {(isLine || isBar) ? <SliderControl ariaLabel="Axis tick-label size" disabled={controlsBusy} label="Axis tick label size" max={48} min={10} onCommit={(value) => saveDesignSettings({ axis_label_size: value })} value={design.axis_label_size} /> : null}
          {(isLine || isBar) ? <SliderControl ariaLabel="Axis-title size" disabled={controlsBusy} label="Axis title size" max={56} min={10} onCommit={(value) => saveDesignSettings({ axis_title_size: value })} value={design.axis_title_size} /> : null}
          {(isLine || isBar) ? <ColorControl disabled={controlsBusy} label="Axis label color" value={design.axis_label_color ?? design.foreground} onCommit={(value) => saveDesignSettings({axis_label_color: value})} /> : null}
          {(isLine || isBar || isPie) ? <SliderControl ariaLabel="Direct-label size" disabled={controlsBusy} label="Direct-label size" max={112} min={10} onCommit={(value) => saveDesignSettings({ line_label_size: value })} value={design.line_label_size} /> : null}
          {isLine ? <label className="field"><span>Line-label color</span><select value={design.line_label_color_mode} disabled={controlsBusy} onChange={(event) => void saveDesignSettings({ line_label_color_mode: event.target.value as "series" | "custom" })}><option value="series">Match series</option><option value="custom">Use one custom color</option></select></label> : null}
          {isLine && design.line_label_color_mode === "custom" ? <ColorControl disabled={controlsBusy} label="Custom line-label color" value={design.line_label_color ?? design.axis_label_color ?? design.foreground} onCommit={(value) => saveDesignSettings({line_label_color: value})} /> : null}
          </div></div>
            <div className="advanced-control-group"><h3>Highlight appearance <InfoTooltip label="Highlight settings help" content="Choose how selected moments are emphasized and how their titles appear during the animation." /></h3><div className="design-control-grid"><ColorControl disabled={controlsBusy} label="Highlight zone color" value={highlightVisuals.zone_color ?? design.accent} onCommit={(value) => saveDesignSettings({highlight_zone_color: value})} /><ColorControl disabled={controlsBusy} label="Highlight text color" value={highlightVisuals.text_color ?? design.foreground} onCommit={(value) => saveDesignSettings({highlight_text_color: value})} /><SliderControl ariaLabel="Highlight animation time" disabled={controlsBusy} displayValue={(value) => `${value.toFixed(1)} s`} label="Highlight animation time" max={10} min={1} onCommit={(value) => saveDesignSettings({highlight_animation_seconds: value})} step={0.5} value={highlightVisuals.animation_duration_seconds ?? 3} /></div></div>
            {(isBar || chartType === "donut") ? <div className="advanced-control-group"><h3>Geometry</h3><div className="design-control-grid">{isBar ? <SliderControl ariaLabel="Bar corners" disabled={controlsBusy} label="Bar corners" max={24} min={0} onCommit={(value) => saveDesignSettings({ bar_corner_radius: value })} value={design.bar_corner_radius} /> : null}{chartType === "donut" ? <SliderControl ariaLabel="Donut center" disabled={controlsBusy} displayValue={(value) => `${Math.round(value * 100)}%`} label="Donut center" max={0.8} min={0.35} onCommit={(value) => saveDesignSettings({ donut_inner_radius: value })} step={0.01} value={design.donut_inner_radius} /> : null}</div></div> : null}
            <details className="advanced-settings nested-settings"><summary>Custom value formatting</summary><div className="export-settings"><label className="field"><span>Prefix</span><input value={textUpdates.drafts.custom_prefix ?? design.value_format?.custom_prefix ?? ""} maxLength={40} onBlur={() => void textUpdates.flush()} onChange={(event) => textUpdates.update("custom_prefix", event.target.value)} placeholder="Revenue: " /></label><label className="field"><span>Suffix</span><input value={textUpdates.drafts.custom_suffix ?? design.value_format?.custom_suffix ?? ""} maxLength={40} onBlur={() => void textUpdates.flush()} onChange={(event) => textUpdates.update("custom_suffix", event.target.value)} placeholder=" users" /></label></div></details>
          </details>
          <div className="design-next-action"><a className="command-link" href="#export">Continue to export</a></div>
          </div>
      {exportView ? <section id="export" className="review-section" tabIndex={-1} aria-labelledby="export-format-heading">
        <h2 id="export-format-heading">Choose your format</h2>
        {!project.project.chart_spec ? <p className="inline-warning">Choose a compatible chart before exporting.</p> : null}
        <div className="export-format-grid" role="group" aria-label="Export format">
          {([{id: "png", title: "PNG", detail: "A crisp image for slides and posts."}, {id: "html", title: "HTML", detail: "An interactive chart that opens in a browser."}, {id: "mp4", title: "MP4", detail: "An animated video ready to share."}] as const).map((option) => <button key={option.id} data-export-format={option.id} aria-label={`${option.title} format`} aria-pressed={format === option.id} className={`export-format-choice${format === option.id ? " selected-format" : ""}`} type="button" disabled={controlsBusy || jobUnfinished || option.id === "mp4" && design.transparent_background} onClick={() => setFormat(option.id)}><strong>{option.title}</strong><span>{option.detail}</span><small>{format === option.id ? "Selected" : "Choose format"}</small></button>)}
        </div>
        {design.transparent_background ? <p className="export-format-note">PNG and HTML support transparency. Turn it off to choose MP4.</p> : null}
        {usage && <p className="export-format-note">
          {allowance?.remaining === 0
            ? `No new ${format.toUpperCase()} renders remain this period. Your previous downloads are still available.`
            : allowance ? `${allowance.remaining} new ${format.toUpperCase()} renders available this period.` : ""}
          {format === "mp4" && ` Your plan supports up to ${usage.video.short_edge}p, ${usage.video.duration} seconds, and ${usage.video.fps} FPS.`}
          {format === "mp4" && usage.video.watermark && " Free videos include a Plotize watermark."}
          {(!usage.render_enabled || usage.suspended) && " New renders are unavailable."}
        </p>}
        {videoOverPlan && usage ? <div className="inline-warning">
          <p>Your saved settings are unchanged. To export on this plan, adjust {[
            resolutionOverPlan ? `resolution (up to ${usage.video.short_edge}p and ${usage.video.long_edge}px on the long edge)` : null,
            exportSettings.video_duration_seconds > usage.video.duration ? `duration (up to ${usage.video.duration} seconds)` : null,
            exportSettings.fps > usage.video.fps ? `frame rate (up to ${usage.video.fps} FPS)` : null,
          ].filter(Boolean).join(", ")}.</p>
          {(!resolutionOverPlan || compatibleResolution) ? <button className="secondary-action" type="button"
            disabled={controlsBusy || jobUnfinished} onClick={() => void saveDesignSettings({
              ...(resolutionOverPlan ? {video_short_edge: compatibleResolution as (720 | 1080)} : {}),
              video_duration_seconds: Math.min(exportSettings.video_duration_seconds, usage.video.duration),
              fps: Math.min(exportSettings.fps, usage.video.fps),
            })}>Fit video to my plan</button> : null}
        </div> : null}
        {upgradeNeeds.length > 0 && <PlanUpgrade needs={upgradeNeeds} />}
        {exportView ? <div className="export-options">
          <h3>Output settings</h3>
          {format === "mp4" ? <label className="field"><span>Custom duration (seconds)</span><input key={exportSettings.video_duration_seconds} aria-label="Custom video duration" type="number" required min={1} max={600} step="any" defaultValue={exportSettings.video_duration_seconds} disabled={controlsBusy || jobUnfinished} onBlur={(event) => {if (event.currentTarget.checkValidity()) void saveDesignSettings({video_duration_seconds: Number(event.currentTarget.value)}); else event.currentTarget.reportValidity();}} /></label> : null}
          <div className="design-control-grid">
            {format === "mp4" && usage ? <label className="field"><span>Video resolution</span>
              <select aria-label="Video resolution" disabled={controlsBusy || jobUnfinished}
                value={[720, 1080].includes(Math.min(exportSettings.width ?? 1080, exportSettings.height ?? 1920)) ? Math.min(exportSettings.width ?? 1080, exportSettings.height ?? 1920) : ""}
                onChange={(event) => void saveDesignSettings({video_short_edge: Number(event.target.value) as 720 | 1080})}>
                <option value="" disabled>Custom resolution</option>
                <option value={720} disabled={usage.video.short_edge < 720 || 720 * aspectLongEdge > usage.video.long_edge}>720p</option>
                <option value={1080} disabled={usage.video.short_edge < 1080 || 1080 * aspectLongEdge > usage.video.long_edge}>1080p{usage.video.short_edge < 1080 || 1080 * aspectLongEdge > usage.video.long_edge ? " (outside your plan)" : ""}</option>
              </select></label> : null}
            <SettingField label="Aspect ratio" help="Choose vertical video, landscape, square, or portrait. The preview uses this same shape."><select aria-label="Export aspect ratio" value={exportSettings.aspect_ratio} disabled={controlsBusy || jobUnfinished} onChange={(event) => void saveDesignSettings({aspect_ratio: event.target.value as "9:16" | "16:9" | "1:1" | "4:5"})}><option value="9:16">9:16 vertical</option><option value="16:9">16:9 landscape</option><option value="1:1">1:1 square</option><option value="4:5">4:5 portrait</option></select></SettingField>
            {format !== "mp4" ? <SettingToggle label="Transparent background" help="Remove the solid canvas background from the image or browser chart."><input aria-label="Export transparent background" type="checkbox" checked={design.transparent_background ?? false} disabled={controlsBusy || jobUnfinished} onChange={(event) => void saveDesignSettings({transparent_background: event.target.checked})} /></SettingToggle> : null}
            {format === "mp4" ? <><SettingField label="Video duration" help="Longer videos give changes and highlights more time on screen."><select aria-label="Export video duration" value={[15, 30, 60].includes(exportSettings.video_duration_seconds) ? exportSettings.video_duration_seconds : ""} disabled={controlsBusy || jobUnfinished} onChange={(event) => void saveDesignSettings({video_duration_seconds: Number(event.target.value)})}><option value="" disabled>Custom duration</option><option value="15">15 seconds</option><option value="30">30 seconds</option><option value="60">60 seconds</option></select></SettingField><SettingField label="Frames per second" help="More frames make motion smoother and can take longer to render."><select aria-label="Export frames per second" value={exportSettings.fps} disabled={controlsBusy || jobUnfinished} onChange={(event) => void saveDesignSettings({fps: Number(event.target.value)})}><option value="24">24 FPS</option><option value="30">30 FPS</option><option value="60">60 FPS</option></select></SettingField></> : null}
          </div>
        </div> : null}
        <dl className="export-output-summary"><div><dt>Canvas size <InfoTooltip label="Resolution help" content="Full-size output follows the selected aspect ratio. No quality reduction is applied." /></dt><dd>{exportSettings.width ?? 1080} x {exportSettings.height ?? 1920} px</dd></div><div><dt>{format === "mp4" ? "Animation" : "Output"}</dt><dd>{format === "mp4" ? `${exportSettings.video_duration_seconds} seconds / ${exportSettings.fps} FPS` : format === "png" ? "Still image" : "Self-contained HTML"}</dd></div></dl>
        {pending && (activeOperation === "export" || activeOperation === "cancel") ? <LoadingStatus compact label={activeOperation === "cancel" ? "Cancelling export..." : format === "mp4" ? "Rendering video..." : `Creating ${format.toUpperCase()} export...`} detail={exportStatus ?? undefined} /> : null}
        {pending && activeOperation === "export" ? <div className="export-progress" role="progressbar" aria-label="Export progress"><span /></div> : null}
        <button className="primary-action export-primary-action" type="button" disabled={controlsBusy || jobUnfinished || !project.project.chart_spec || videoOverPlan || usage?.suspended || usage?.render_enabled === false} onClick={() => void startJob(format)}>{controlsBusy ? "Working..." : `Export ${format.toUpperCase()}`}</button>
        {(exportStatus ?? status) ? <p className="save-status" role="status">{exportStatus ?? status}</p> : null}
        {job ? <JobPanel job={job} artifact={artifacts.find((item) => item.artifact_id === job.artifact_id)} onCancel={cancelCurrentJob} onRetry={() => void startJob(job.format)} onRefresh={() => void startJob(job.format, false, project, undefined, job)} polling={exportRequested} disabled={activeOperation === "cancel" || activeOperation === "save"} /> : null}
      </section> : null}
        </div>
        <aside className="design-live-preview" id="design-preview" aria-labelledby="design-preview-heading">
          <div className="design-preview-heading"><h2 id="design-preview-heading">{exportView ? "Final appearance" : "Preview"}</h2><span className="design-preview-state">{previewState}</span>{exportView ? <p className="export-preview-note">Still preview{format === "mp4" ? ". The downloaded video includes animation." : ", not the downloaded file."}</p> : null}</div>
          <div className={`design-preview-stage${design.transparent_background ? " transparent-preview" : ""}`}>
            {previewUrl ? <img className="chart-preview design-preview" src={previewUrl} alt={`PNG preview of ${project.project.title} using the ${design.name} profile`} /> : <div className="design-preview-placeholder" aria-busy={activeOperation === "preview"} style={{background: design.background, color: design.foreground}}><strong>{project.project.chart_spec?.title ?? project.project.title}</strong>{project.project.chart_spec ? <span>{previewState}</span> : <a href={`/projects/${projectId}/chart`}>Choose a chart</a>}</div>}
          </div>
          {pending && (activeOperation === "save" || activeOperation === "preview") ? <LoadingStatus compact label={activeOperation === "save" ? "Saving design..." : "Updating chart preview..."} /> : null}
          {!exportView && status ? <p className="save-status design-preview-status" role="status">{status}</p> : null}
          {previewError ? <p className="inline-error" role="alert">{previewError}</p> : null}
          <div className="design-preview-actions"><button className="secondary-action" type="button" disabled={pending || !project.project.chart_spec || Object.keys(textUpdates.drafts).length > 0} onClick={() => { if (projectRef.current) schedulePreview(projectRef.current, 0); }}>Refresh preview</button>{previewUrl ? <a className="text-link" href={previewUrl} target="_blank" rel="noreferrer">Open full preview</a> : null}</div>
        </aside>
      </div>

      {exportView ? <section className="review-section export-downloads"><h2>Downloads</h2>{downloadArtifacts.length ? <><ArtifactDownloads artifacts={downloadArtifacts.slice(0, 3)} />{downloadArtifacts.length > 3 ? <details><summary>Previous files ({downloadArtifacts.length - 3})</summary><ArtifactDownloads artifacts={downloadArtifacts.slice(3)} /></details> : null}</> : <p className="hint">Your completed files will appear here.</p>}</section> : null}

    </section>
  );
}

function JobPanel({ job, artifact, onCancel, onRetry, onRefresh, polling, disabled }: { job: ExportJob; artifact?: ProjectArtifact; onCancel: () => Promise<void>; onRetry: () => void; onRefresh: () => void; polling: boolean; disabled: boolean }) {
  const unfinished = job.status === "queued" || job.status === "running";
  return <div className={`job-panel job-${job.status}`}>
    <div><strong>{job.format.toUpperCase()} export: {job.status}</strong><span>{job.status === "queued" ? "Waiting to start" : job.status === "running" ? "Creating your file" : job.status === "succeeded" ? "Your file is ready." : job.status === "cancelled" ? "Export cancelled. You can start another." : "Your chart and settings have been kept."}</span></div>
    {job.status === "queued" ? <button className="secondary-action" type="button" disabled={disabled} onClick={() => void onCancel()}>Cancel export</button> : null}
    {unfinished && !polling ? <><p>Check the latest status before starting another export.</p><button type="button" className="secondary-action" onClick={onRefresh} disabled={disabled}>Check export status</button></> : null}
    {job.status === "succeeded" && job.artifact_id ? <><a className="command-link export-download-action" href={artifactContentUrl(job.artifact_id)} download>Download {job.format.toUpperCase()}</a><p className="hint">{artifact ? `${formatBytes(artifact.size_bytes)} / ` : ""}Revision {job.project_revision}{job.duration_seconds != null ? ` / Created in ${Math.max(0, Math.round(job.duration_seconds))}s` : ""}</p></> : null}
    {job.status === "failed" ? <><p className="field-error">{job.error_message ?? "The export failed. Try again or review the details below."}</p><button className="secondary-action" type="button" disabled={disabled || polling} onClick={onRetry}>Retry export</button></> : null}
    <details><summary>{job.status === "failed" ? "Error details" : "Export details"}</summary><p>Reference: {job.job_id}</p>{job.status === "failed" ? <pre>{[job.stderr, job.stdout].filter(Boolean).join("\n\n") || "No additional details are available."}</pre> : <p>Saved project revision {job.project_revision}</p>}</details>
  </div>;
}

function ArtifactDownloads({artifacts}: {artifacts: ProjectArtifact[]}) {
  return <ul className="export-download-list">{artifacts.map((artifact) => <li key={artifact.artifact_id}><div><strong>{artifact.format.toUpperCase()}</strong><span>{formatBytes(artifact.size_bytes)} / Revision {artifact.project_revision}</span><time dateTime={artifact.created_at}>{new Date(artifact.created_at).toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"})}</time></div><a className="text-link" href={artifactContentUrl(artifact.artifact_id)} download>Download {artifact.format.toUpperCase()}</a></li>)}</ul>;
}

function SettingField({children, help, label}: {children: ReactNode; help: string; label: string}) { return <div className="field-with-info"><label className="field"><span>{label}</span>{children}</label><InfoTooltip label={`${label} help`} content={help} /></div>; }
function SettingToggle({children, help, label}: {children: ReactNode; help: string; label: string}) { return <div className="field-with-info toggle-with-info"><label className="toggle-field">{children} {label}</label><InfoTooltip label={`${label} help`} content={help} /></div>; }

function seriesColor(index: number, accent: string): string { return index === 0 ? accent : defaultSeriesColors[index % defaultSeriesColors.length]; }
function normalizeLineBreaks(value: string): string { return value.replace(/\\n/g, "\n"); }
function SliderControl({ ariaLabel, disabled, displayValue = (value: number) => `${value} px`, label, max, min, onCommit, step = 1, value }: { ariaLabel: string; disabled: boolean; displayValue?: (value: number) => string; label: string; max: number; min: number; onCommit: (value: number) => void; step?: number; value: number }) { const [draft, setDraft] = useState(value); useEffect(() => setDraft(value), [value]); const commit = () => { if (draft !== value) onCommit(draft); }; return <label className="field slider-field"><span>{label}<output>{displayValue(draft)}</output></span><input aria-label={ariaLabel} type="range" min={min} max={max} step={step} value={draft} disabled={disabled} onBlur={commit} onKeyUp={(event) => { if (event.key.startsWith("Arrow")) commit(); }} onPointerUp={commit} onChange={(event) => setDraft(Number(event.target.value))} /></label>; }
function profileColor(profile: DesignName, key: "background" | "foreground" | "accent"): string { const values: Record<DesignName, Record<typeof key, string>> = { clean: { background: "#ffffff", foreground: "#162126", accent: "#075b63" }, dark: { background: "#111716", foreground: "#f5f7f6", accent: "#59c3b6" }, editorial: { background: "#f4f1ea", foreground: "#1d2423", accent: "#b4482d" }, social: { background: "#f7f7f5", foreground: "#162126", accent: "#e55d3a" }, minimal: { background: "#ffffff", foreground: "#222222", accent: "#222222" } }; return values[profile][key]; }
function formatBytes(value: number): string { return `${(value / 1024).toFixed(value < 1024 ? 0 : 1)} KB`; }
function delay(milliseconds: number) { return new Promise((resolve) => setTimeout(resolve, milliseconds)); }
function messageFor(reason: unknown): string { return reason instanceof ApiRequestError || reason instanceof Error ? reason.message : "The request could not be completed."; }
