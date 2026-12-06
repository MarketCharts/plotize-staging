"use client";

import {useEffect, useRef, useState} from "react";
import Link from "next/link";
import {useParams, useRouter} from "next/navigation";
import {LoadingStatus} from "@/components/LoadingStatus";
import {WorkspaceHeader} from "@/components/WorkspaceHeader";
import {
  ApiRequestError, artifactContentUrl, createPngPreview, getExportJob,
  getProject, getProjectArtifacts, refreshProjectRecommendations,
  selectProjectChart, selectProjectDesign, selectProjectSeries, type ProjectRead, type ExportJob,
} from "@/lib/api/projects";

type ChartType = "line" | "bar" | "pie" | "donut";
type ChartChoice = "line" | "horizontal_bar" | "vertical_bar" | "pie" | "donut";
const choices: Array<{id: ChartChoice; type: ChartType; title: string; description: string}> = [
  {id: "line", type: "line", title: "Line", description: "Follow changes over time with lines."},
  {id: "horizontal_bar", type: "bar", title: "Horizontal Bar", description: "Compare categories, with room for long names."},
  {id: "vertical_bar", type: "bar", title: "Vertical Bar", description: "Compare categories in columns."},
  {id: "pie", type: "pie", title: "Pie", description: "Show how categories make up a whole."},
  {id: "donut", type: "donut", title: "Donut", description: "A part-to-whole view with an open center."},
];

export default function ChartWorkspacePage() {
  const {projectId} = useParams<{projectId: string}>();
  const router = useRouter();
  const [project, setProject] = useState<ProjectRead | null>(null);
  const [seriesIds, setSeriesIds] = useState<string[]>([]);
  const [preview, setPreview] = useState<{url: string; choice: ChartChoice; revision: number} | null>(null);
  const [status, setStatus] = useState("Loading project...");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [requestedChoice, setRequestedChoice] = useState<ChartChoice | null>(null);
  const projectRef = useRef<ProjectRead | null>(null);
  const mutationQueue = useRef<Promise<void>>(Promise.resolve());
  const previewSequence = useRef(0);
  const mounted = useRef(false);
  const initialLoad = useRef<{id: string; request: Promise<ProjectRead>} | null>(null);

  useEffect(() => {
    let active = true;
    mounted.current = true;
    if (initialLoad.current?.id !== projectId) initialLoad.current = {id: projectId, request: loadProject()};
    void initialLoad.current.request.then(async (result) => {
      if (!active) return;
      projectRef.current = result;
      setProject(result);
      setSeriesIds((result.project.selected_series ?? []).map((series) => series.source));
      setStatus("");
      if (result.project.chart_spec) {
        const artifacts = await getProjectArtifacts(projectId);
        if (!active || previewSequence.current > 0) return;
        const cached = artifacts.find((item) => item.format === "png" &&
          item.project_revision === result.revision && item.current_renderer !== false);
        const choice = selectedChoice(result);
        if (cached && choice) setPreview({url: artifactContentUrl(cached.artifact_id), choice, revision: result.revision});
      }
    }).catch((reason) => {
      if (active) { setError(messageFor(reason)); setStatus(""); }
    });
    return () => { active = false; mounted.current = false; };
  }, [projectId]);

  async function loadProject() {
    const loaded = await getProject(projectId);
    return refreshProjectRecommendations(projectId, loaded.revision);
  }

  async function generatePreview(target: ProjectRead, sequence: number) {
    setPreviewing(true);
    setStatus("Updating chart preview...");
    try {
      // Accept the revision-bound job before another mutation, but do not hold
      // the save queue while the worker renders or while we poll its result.
      const job = await createPngPreview(projectId, target.revision);
      void finishPreview(target, sequence, job);
    } catch (reason) {
      if (mounted.current && sequence === previewSequence.current) {
        setError(messageFor(reason)); setStatus(""); setPreviewing(false);
      }
    }
  }

  async function finishPreview(target: ProjectRead, sequence: number, initialJob: ExportJob) {
    const choice = selectedChoice(target);
    if (!choice) return;
    const current = () => mounted.current && previewSequence.current === sequence;
    try {
      let job = initialJob;
      while (current() && (job.status === "queued" || job.status === "running")) {
        await new Promise((resolve) => setTimeout(resolve, 700));
        if (!current()) return;
        job = await getExportJob(job.job_id);
      }
      if (!current()) return;
      if (job.status !== "succeeded" || !job.artifact_id) throw new Error(job.error_message ?? "The preview could not be created. Try Refresh preview.");
      setPreview({url: artifactContentUrl(job.artifact_id), choice, revision: target.revision});
      setStatus("Preview ready.");
    } catch (reason) {
      if (current()) { setError(messageFor(reason)); setStatus(""); }
    } finally {
      if (current()) setPreviewing(false);
    }
  }

  async function update(action: (current: ProjectRead) => Promise<ProjectRead>) {
    const sequence = ++previewSequence.current;
    setPending(true);
    setPreviewing(false);
    setError(null);
    setStatus("Saving chart settings...");
    const operation = mutationQueue.current.then(async () => {
      if (!mounted.current || !projectRef.current) return;
      try {
        const result = await action(projectRef.current);
        projectRef.current = result;
        if (!mounted.current) return;
        setProject(result);
        router.refresh();
        if (sequence !== previewSequence.current) return;
        setRequestedChoice(null);
        if (result.project.chart_spec) await generatePreview(result, sequence);
        else { setPreview(null); setStatus("Series saved. Choose a chart to continue."); }
      } catch (reason) {
        if (mounted.current && sequence === previewSequence.current) {
          setRequestedChoice(null); setError(messageFor(reason)); setStatus("");
        }
      } finally {
        if (mounted.current && sequence === previewSequence.current) setPending(false);
      }
    });
    mutationQueue.current = operation;
    await operation;
  }

  function chooseChart(choice: typeof choices[number]) {
    if (!project || !project.project.chart_recommendations?.find((item) => item.chart_type === choice.type)?.compatible) return;
    setRequestedChoice(choice.id);
    void update(async (current) => {
      let saved = current;
      if (selectedChoice(current) !== choice.id) {
        saved = await selectProjectChart(projectId, current.revision, choice.type);
        // Keep the acknowledged revision if the following orientation save fails.
        projectRef.current = saved;
        if (mounted.current) setProject(saved);
        if (choice.type === "bar") saved = await selectProjectDesign(projectId, saved.revision, {bar_orientation: choice.id === "horizontal_bar" ? "horizontal" : "vertical"});
      }
      return saved;
    });
  }

  if (!project) return <section className="page-shell">{error ? <div className="error-state" role="alert"><h1>Chart unavailable</h1><p>{error}</p></div> : <LoadingStatus label="Loading your chart choices..." />}</section>;
  const data = project.project;
  const series = data.selected_series ?? [];
  const selected = requestedChoice ?? selectedChoice(project);
  const temporal = series.length > 0;
  const design = data.design_profile;
  const seriesDirty = seriesIds.length !== series.length || series.some((item) => !seriesIds.includes(item.source));
  const best = data.chart_recommendations?.find((item) => item.compatible);
  const chosen = choices.find((item) => item.id === selected);
  const recommendation = data.chart_recommendations?.find((item) => item.chart_type === chosen?.type);

  return <section className="page-shell chart-workspace chart-phase3">
    <WorkspaceHeader eyebrow="Step 2: Chart" title="Find the right view" description="Choose a chart, check the preview, then pick the moments to feature." help="Recommendations reflect your selected data. You can choose any compatible chart." />
    {error ? <p className="inline-error" role="alert">{error}</p> : null}
    <div className="chart-editor-layout">
      <div className="chart-editor-controls">
        {temporal ? <section className="chart-time-settings" aria-labelledby="time-axis-heading">
          <div className="chart-section-heading"><h2 id="time-axis-heading">Time axis</h2></div>
          <label className="field"><span>Time spacing</span>
            <select value={design.time_axis_mode ?? "real"} disabled={pending || seriesDirty}
              onChange={(event) => {
                const mode = event.target.value as "real" | "compressed" | "adaptive";
                void update(current => selectProjectDesign(projectId, current.revision, {time_axis_mode: mode}));
              }}>
              <option value="real">Real time</option>
              <option value="compressed">Compressed time</option>
              <option value="adaptive">{project.recommend_adaptive_time ? "Adaptive time (recommended)" : "Adaptive time"}</option>
            </select>
          </label>
          {project.recommend_adaptive_time && (design.time_axis_mode ?? "real") === "real"
            ? <p className="hint">Long gaps take up much of this timeline. Try Adaptive time to shorten them.</p>
            : null}
          {design.time_axis_mode === "compressed" ? <p className="hint">Observations are evenly spaced. Dates and values stay the same.</p> : null}
          {design.time_axis_mode === "adaptive" ? <p className="hint">Unusually long gaps are shortened. Dates and values stay the same.</p> : null}
        </section> : null}
        <section className="chart-type-section" aria-labelledby="chart-type-heading">
          <div className="chart-section-heading"><h2 id="chart-type-heading">Chart type</h2><span>{selected ? chosen?.title : "Choose one"}</span></div>
          <div className="chart-type-grid">
            {choices.map((choice) => {
              const fit = data.chart_recommendations?.find((item) => item.chart_type === choice.type);
              const compatible = fit?.compatible ?? false;
              const recommended = compatible && best?.chart_type === choice.type;
              const active = selected === choice.id;
              return <article key={choice.id} data-chart-choice={choice.id} className={`chart-choice${active ? " selected-chart" : ""}${!compatible ? " unavailable-chart" : ""}`}>
                <ChartThumbnail choice={choice.id} />
                <div className="chart-choice-heading"><h3>{choice.title}</h3><span className={`chart-fit ${recommended ? "recommended" : ""}`}>{recommended ? "Recommended" : compatible ? "Compatible" : "Unavailable"}</span></div>
                <p>{compatible ? choice.description : fit?.reason ?? "Review the data before choosing this chart."}</p>
                <button className="secondary-action" type="button" aria-pressed={active} disabled={seriesDirty || !compatible} onClick={() => chooseChart(choice)}>{active ? "Selected" : "Select"}</button>
              </article>;
            })}
          </div>
          {recommendation?.warnings?.length ? <div className="chart-data-notice" role="note"><strong>Before you continue</strong><ul>{recommendation.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul></div> : null}
          {recommendation ? <details className="chart-fit-details"><summary>Why this chart?</summary><p>{recommendation.reason}</p></details> : null}
        </section>
        {temporal ? <details className="chart-series-settings"><summary>Included series <span>{series.length}</span></summary><p className="hint">Keep the series you want to compare. Applying a change resets the chart choice and removes titles and highlights that depend on excluded series. Re-import to restore excluded series.</p><fieldset disabled={pending} className="series-list">{series.map((item) => <label key={item.source}><input type="checkbox" checked={seriesIds.includes(item.source)} onChange={() => setSeriesIds((current) => current.includes(item.source) ? current.filter((id) => id !== item.source) : [...current, item.source])} /><span>{design.series_styles?.[item.source]?.display_name ?? item.label}</span><small>{item.unit}</small></label>)}</fieldset>{seriesDirty ? <div className="chart-series-actions"><button type="button" className="secondary-action" disabled={pending || !seriesIds.length} onClick={() => void update((current) => selectProjectSeries(projectId, current.revision, seriesIds))}>Save included series</button><button type="button" className="text-action" disabled={pending} onClick={() => setSeriesIds(series.map((item) => item.source))}>Discard changes</button>{!seriesIds.length ? <p className="field-error">Keep at least one series.</p> : null}</div> : null}</details> : null}
      </div>
      <aside className="chart-preview-panel" aria-labelledby="chart-preview-heading" aria-busy={pending || previewing}>
        <div className="chart-section-heading"><h2 id="chart-preview-heading">Current preview</h2><span>{chosen?.title ?? "No chart selected"}</span></div>
        <div className="chart-continue">{selected && !pending && !seriesDirty ? <Link className="command-link" href={`/projects/${projectId}/highlights`}>Continue to highlights</Link> : <button className="primary-action" type="button" disabled>Continue to highlights</button>}<small>{seriesDirty ? "Apply or discard your series changes first." : selected ? "Next: choose highlights and titles" : "Choose a chart to continue."}</small></div>
        {preview ? <div className="chart-choice-preview"><img className="chart-preview" src={preview.url} alt={`Generated ${choices.find((item) => item.id === preview.choice)?.title} preview for ${data.title}`} /></div> : <div className="chart-preview-empty"><ChartThumbnail choice={selected ?? "line"} /><strong>{pending ? "Preparing your preview" : "Your chart will appear here"}</strong><p>Choose a compatible chart to get started.</p></div>}
        {pending || previewing ? <LoadingStatus compact label={status} /> : status ? <p className="save-status" role="status">{status}</p> : null}
        {preview && preview.revision !== project.revision && !pending && !previewing ? <p className="hint">Settings are saved. Refresh to see the latest preview.</p> : null}
        <button className="secondary-action" type="button" disabled={pending || previewing || seriesDirty || !selected} onClick={() => void update(async (current) => current)}>Refresh preview</button>
        <p className="hint chart-preview-caption">Final chart state</p>
      </aside>
    </div>
  </section>;
}

function ChartThumbnail({choice}: {choice: ChartChoice}) {
  return <div className={`chart-thumbnail thumbnail-${choice}`} aria-hidden="true">{[0, 1, 2, 3].map((index) => <span key={index} />)}</div>;
}
function selectedChoice(project: ProjectRead): ChartChoice | null {
  const type = project.project.chart_spec?.chart_type;
  return choices.some((choice) => choice.id === type) ? type as ChartChoice : null;
}
function messageFor(reason: unknown): string {
  return reason instanceof ApiRequestError || reason instanceof Error ? reason.message : "The chart could not be updated. Try again.";
}
