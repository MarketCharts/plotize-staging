"use client";

import Link from "next/link";
import {useParams, useRouter} from "next/navigation";
import {useEffect, useRef, useState} from "react";

import {MovementMiniPreview} from "@/components/MovementMiniPreview";
import {InfoTooltip} from "@/components/InfoTooltip";
import {LoadingStatus} from "@/components/LoadingStatus";
import {StoryMomentCopyEditor} from "@/components/StoryMomentCopyEditor";
import {WorkspaceHeader} from "@/components/WorkspaceHeader";

import {useAccountUsage} from "@/lib/api/usage";
import {flushPendingTextUpdates} from "@/lib/useDebouncedTextUpdates";
import {
  ApiRequestError,
  createManualHighlight,
  saveCustomHighlight,
  saveStoryMomentPresentation,
  deleteProjectHighlight,
  discoverProjectResearchHighlights,
  getProject,
  getProjectMovements,
  getProjectResearchHighlights,
  generateStoryMomentAiCopy,
  overrideStoryMomentCopy,
  selectDetectedHighlight,
  selectStoryMomentCopy,
  setProjectResearchHighlightSelected,
  type MovementList,
  type ProjectRead,
  type ResearchHighlightList,
  updateProjectAiContext,
} from "@/lib/api/projects";

type HighlightTab = "movements" | "research";
type MovementSort = "best" | "chronological" | "largest" | "fastest";
type Movement = MovementList["movements"][number];
type Presentation = NonNullable<MovementList["presentations"]>[number];
type ResearchEvent = ResearchHighlightList["events"][number];
type HighlightSource = "movement" | "research" | "manual";
type CustomDraft = {
  id?: string; title: string; start: string; end: string; seriesId: string;
  source?: HighlightSource; multipleSeriesIds?: string[]; adjusted?: boolean;
  original?: {start: string; end: string; seriesIds: string[]};
};
type DeferredAiAction = {
  run: (current: ProjectRead) => Promise<ProjectRead>;
  successMessage: string;
  refreshResearch: boolean;
  loadingMessage: string;
};

const CARD_LIMIT = 12;
const PALETTE = ["#32d6c5", "#ff6b4a", "#ffd166", "#68a6ff", "#d48cff"];

export default function HighlightsWorkspacePage() {
  const {projectId} = useParams<{projectId: string}>();
  const router = useRouter();
  const [project, setProject] = useState<ProjectRead | null>(null);
  const {usage, hosted, loading: planLoading} = useAccountUsage(project?.revision);
  const researchLocked = hosted !== false && (usage?.plan !== "pro" || usage.suspended);
  const projectRef = useRef<ProjectRead | null>(null);
  const mutationQueue = useRef<Promise<unknown>>(Promise.resolve());
  projectRef.current = project;
  const [movements, setMovements] = useState<MovementList | null>(null);
  const [research, setResearch] = useState<ResearchHighlightList | null>(null);
  const [tab, setTab] = useState<HighlightTab>("movements");
  const [seriesFilter, setSeriesFilter] = useState("all");
  const [sort, setSort] = useState<MovementSort>("best");
  const [visibleCount, setVisibleCount] = useState(CARD_LIMIT);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [expandedCopyId, setExpandedCopyId] = useState<string | null>(null);
  const [customDraft, setCustomDraft] = useState<CustomDraft | null>(null);
  const [editTarget, setEditTarget] = useState<string | null>(null);
  const [researchScope, setResearchScope] = useState<"timeframe" | "movements" | "both">("both");
  const [researchVisibleCount, setResearchVisibleCount] = useState(8);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("Loading story moments...");
  const [pending, setPending] = useState(false);
  const [aiContextDraft, setAiContextDraft] = useState("");
  const [aiContextOpen, setAiContextOpen] = useState(false);
  const [deferredAiAction, setDeferredAiAction] = useState<DeferredAiAction | null>(null);
  const aiRequestInFlight = useRef(false);
  const feedbackRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => { void load(); }, [projectId]);
  useEffect(() => { if (error) feedbackRef.current?.scrollIntoView({block: "nearest", behavior: "smooth"}); }, [error]);
  useEffect(() => {
    if (!editTarget) return;
    const card = document.getElementById(`story-${editTarget}`);
    if (!card) return;
    card.scrollIntoView({behavior: "smooth", block: "start"});
    card.querySelector<HTMLTextAreaElement>("textarea")?.focus({preventScroll: true});
    setEditTarget(null);
  }, [editTarget, tab, seriesFilter, visibleCount, researchVisibleCount]);

  async function load() {
    try {
      const [nextProject, nextMovements, nextResearch] = await Promise.all([
        getProject(projectId),
        getProjectMovements(projectId),
        getProjectResearchHighlights(projectId),
      ]);
      setProject(nextProject);
      setMovements(nextMovements);
      setResearch(nextResearch);
      setStatus("");
    } catch (reason) {
      setError(messageFor(reason));
      setStatus("");
    }
  }

  async function mutate(
    action: (current: ProjectRead) => Promise<ProjectRead>,
    message: string,
    refreshResearch = false,
    baseProject: ProjectRead | null = project,
    loadingMessage = "Saving selection...",
  ): Promise<ProjectRead | null> {
    const operation = mutationQueue.current.then(() => commitMutation(action, message, refreshResearch, loadingMessage));
    mutationQueue.current = operation.catch(() => undefined);
    return operation;
  }

  async function commitMutation(
    action: (current: ProjectRead) => Promise<ProjectRead>,
    message: string,
    refreshResearch: boolean,
    loadingMessage: string,
  ): Promise<ProjectRead | null> {
    const baseProject = projectRef.current;
    if (!baseProject) return null;
    setPending(true);
    setError(null);
    setStatus(loadingMessage);
    try {
      const result = await action(baseProject);
      projectRef.current = result;
      setProject(result);
      if (research) {
        setResearch({...research, revision: result.revision, events: result.project.research_highlights ?? []});
      }
      if (refreshResearch) setResearch(await getProjectResearchHighlights(projectId));
      router.refresh();
      setStatus(refreshResearch && (!result.project.research_cache_key || !result.project.research_highlights?.length)
        ? "No new verified external events were found. Saved events were kept. Try another search focus or edit the AI context."
        : message);
      return result;
    } catch (reason) {
      setError(messageFor(reason));
      setStatus("");
      return null;
    } finally {
      setPending(false);
    }
  }

  async function requestAiAction(
    run: (current: ProjectRead) => Promise<ProjectRead>,
    successMessage: string,
    refreshResearch = false,
    loadingMessage = "Generating AI titles...",
  ): Promise<boolean> {
    if (!project || aiRequestInFlight.current) return false;
    if (usage?.suspended || usage?.ai_enabled === false) {
      setError("AI is currently unavailable. You can still edit titles manually.");
      return false;
    }
    if (!project.project.ai_context?.trim()) {
      setAiContextDraft("");
      setDeferredAiAction({run, successMessage, refreshResearch, loadingMessage});
      setAiContextOpen(true);
      return true;
    }
    aiRequestInFlight.current = true;
    try { return Boolean(await mutate(run, successMessage, refreshResearch, project, loadingMessage)); }
    finally { aiRequestInFlight.current = false; }
  }

  async function saveAiContext(aiContext: string | null): Promise<void> {
    if (!project) return;
    const normalized = aiContext?.trim() || null;
    if (deferredAiAction && !normalized) return;
    const saved = await mutate(
      (current) => updateProjectAiContext(projectId, current.revision, normalized),
      normalized ? "AI context saved." : "AI context removed.",
    );
    if (!saved) return;
    setAiContextOpen(false);
    const deferred = deferredAiAction;
    setDeferredAiAction(null);
    if (deferred) {
      await mutate(
        deferred.run,
        deferred.successMessage,
        deferred.refreshResearch,
        saved,
        deferred.loadingMessage,
      );
    }
  }

  function editAiContext() {
    setDeferredAiAction(null);
    setAiContextDraft(project?.project.ai_context ?? "");
    setAiContextOpen(true);
  }

  async function editHighlight(id: string, source: HighlightSource) {
    if (!await flushPendingTextUpdates()) return;
    await mutationQueue.current;
    const current = projectRef.current;
    if (!current) return;
    const item = source === "movement" ? current.project.highlights?.find((value) => value.id === id)
      : source === "research" ? current.project.research_highlights?.find((value) => value.id === id)
      : current.project.custom_highlights?.find((value) => value.id === id);
    if (!item) return;
    const originalIds = "related_series_ids" in item ? item.related_series_ids ?? [] : "series_id" in item && item.series_id ? [item.series_id] : [];
    const override = item.presentation_override;
    const ids = override?.series_ids ?? originalIds;
    setCustomDraft({id, source, title: item.active_copy?.text ?? ("headline" in item ? item.headline : ""),
      start: utcField(override?.start_timestamp ?? item.start_timestamp), end: utcField(override?.end_timestamp ?? item.end_timestamp),
      seriesId: ids.length > 1 ? "__multiple" : ids[0] ?? "", multipleSeriesIds: ids,
      adjusted: Boolean(override), original: {start: utcField(item.start_timestamp), end: utcField(item.end_timestamp), seriesIds: originalIds},
    });
    setExpandedCopyId(null);
    setTab(source === "research" ? "research" : "movements");
    setEditTarget("custom-editor");
  }

  if (error && !project) return <section className="page-shell error-state"><h1>Highlights unavailable</h1><p>{error}</p></section>;
  if (!project) return <p className="status page-shell">{status}</p>;

  const series = project.project.selected_series ?? [];
  const highlights = project.project.highlights ?? [];
  const customHighlights = project.project.custom_highlights ?? [];
  const researchEvents = research?.events ?? project.project.research_highlights ?? [];
  const presentationById = new Map((movements?.presentations ?? []).map((item) => [item.movement_id, item]));
  const rankedMovements = movements?.movements ?? [];
  const filteredMovements = sortMovements(
    rankedMovements.filter((movement) => seriesFilter === "all" || movement.series_id === seriesFilter),
    sort,
  );
  const selectedResearch = researchEvents.filter((item) => item.selected && item.enabled);
  const selectedCount = highlights.filter((item) => item.enabled).length + selectedResearch.length + customHighlights.filter((item) => item.enabled).length;
  const chartType = project.project.chart_spec?.chart_type ?? "line";
  const highlightEditor = customDraft ? <CustomHighlightForm key={customDraft.id ?? "new"} draft={customDraft} disabled={pending} series={series} project={project} onCancel={() => setCustomDraft(null)} onSave={async (draft) => {
    const result = await mutate((current) => draft.id
      ? saveStoryMomentPresentation(projectId, draft.id, {expected_revision: current.revision, title: draft.title,
        start_timestamp: utcIso(draft.start), end_timestamp: utcIso(draft.end),
        series_ids: draft.seriesId === "__multiple" ? draft.multipleSeriesIds ?? [] : draft.seriesId ? [draft.seriesId] : []})
      : saveCustomHighlight(projectId, {expected_revision: current.revision, title: draft.title, start_timestamp: utcIso(draft.start), end_timestamp: utcIso(draft.end), series_id: draft.seriesId || null}),
      draft.id ? "Highlight updated. Original facts were kept." : "Custom highlight added to your story.");
    if (result) setCustomDraft(null);
  }} /> : null;

  return <section className="page-shell highlights-workspace story-moment-workspace story-phase4">
    <WorkspaceHeader eyebrow="Step 3: Highlights & Titles" title="Build your story" description="Select the moments you want to feature, then choose a title for each one." help="Use data movements, optional external research, or both." />
    {usage && <p className="hint">
      {usage.suspended || !usage.ai_enabled
        ? "AI is currently unavailable."
        : `${usage.usage.ai_title?.remaining ?? 0} AI title requests and ${usage.usage.ai_research?.remaining ?? 0} research requests remaining this period.`}
    </p>}
    {tab === "research" && usage?.plan === "pro" && usage.ai_enabled && !usage.suspended && usage.usage.ai_research?.remaining === 0 &&
      <div className="inline-warning"><p>Your AI Research allowance is used up for this period. Keep using saved events, or add a custom highlight without AI.</p>

      </div>}
    <div className="story-page-actions"><a href="#your-story">Your story <span>{selectedCount}</span></a><Link className="command-link" href={`/projects/${projectId}/design`}>Continue to design</Link></div>
    {project.project.ai_context ? <div className="ai-context-summary"><span><strong>AI context:</strong> {project.project.ai_context}</span><button onClick={editAiContext} type="button">Edit</button></div> : null}
    <div ref={feedbackRef} aria-live="polite">
    {error ? <p className="inline-error" role="alert">{error}</p> : null}
    {!pending && status ? <p role="status">{status}</p> : null}
    {pending ? <LoadingStatus label={status} compact /> : null}
    </div>
    {project.project.highlight_schedule_warnings?.length ? <p className="inline-warning" role="status">{project.project.highlight_schedule_warnings[0]}</p> : null}

    <div className="story-workspace-layout"><div className="story-candidates">
    <div aria-label="Highlight source" className="story-source-tabs" role="tablist">
      <button aria-controls="movement-candidates" id="movements-tab" aria-selected={tab === "movements"} className={tab === "movements" ? "active" : ""} onClick={() => setTab("movements")} role="tab" type="button"><span>Data movements</span><small>Changes in your data</small></button>
      <button aria-controls="research-candidates" id="research-tab" aria-selected={tab === "research"} className={tab === "research" ? "active research-tab" : "research-tab"} onClick={() => setTab("research")} role="tab" type="button"><span>AI Research</span><small>Events that add context</small></button>
    </div>

    {tab === "research" ? highlightEditor : null}

    {tab === "movements" ? <section aria-label="Data movement candidates" id="movement-candidates" aria-labelledby="movements-tab" className="story-source-panel" role="tabpanel">
      <div className="custom-highlight-heading"><h2>Movement highlights <InfoTooltip label="Movement highlights help" content="Movement highlights find notable rises, falls, and turning points in the data. Select the ones you want to feature." /></h2><button className="secondary-action" disabled={pending || !series.length} type="button" aria-expanded={Boolean(customDraft)} aria-controls="story-custom-editor" onClick={() => {
        const timestamps = series.flatMap((item) => item.points.map((point) => point.timestamp)).sort();
        const start = timestamps[0];
        const end = timestamps.find((value) => value > start) ?? start;
        setCustomDraft({title: "", start: utcField(start), end: utcField(end), seriesId: series.length === 1 ? series[0].source : ""});
        setEditTarget("custom-editor");
      }}>+ Create custom highlight</button></div>
      {highlightEditor}
      <div className="candidate-toolbar">
        <div className="series-filter" role="group" aria-label="Filter by series">
          <button className={seriesFilter === "all" ? "active" : ""} onClick={() => setSeriesFilter("all")} type="button">All <span>{rankedMovements.length}</span></button>
          {series.map((item) => {
            const count = rankedMovements.filter((movement) => movement.series_id === item.source).length;
            if (!count) return null;
            return <button className={seriesFilter === item.source ? "active" : ""} key={item.source} onClick={() => setSeriesFilter(item.source)} type="button">{displayName(project, item.source, item.label)} <span>{count}</span></button>;
          })}
        </div>
        <label className="compact-select"><span>Order</span><select aria-label="Movement order" value={sort} onChange={(event) => setSort(event.target.value as MovementSort)}><option value="best">Best first</option><option value="chronological">Chronological</option><option value="largest">Largest change</option><option value="fastest">Fastest</option></select></label>
      </div>

      {filteredMovements.length ? <div className="movement-card-grid">{filteredMovements.slice(0, visibleCount).map((movement) => {
        const presentation = presentationById.get(movement.id);
        if (!presentation) return null;
        const selectedHighlight = findSelectedMovement(highlights, movement);
        const itemSeries = series.find((item) => item.source === movement.series_id);
        const seriesIndex = series.findIndex((item) => item.source === movement.series_id);
        const color = seriesColor(project, movement.series_id ?? "", seriesIndex);
        const expanded = expandedId === movement.id;
        return <article className={`movement-candidate-card${selectedHighlight ? " selected" : ""}`} data-movement-id={movement.id} id={selectedHighlight ? `story-${selectedHighlight.id}` : undefined} key={movement.id}>
          <button aria-expanded={expanded} className="candidate-card-main" onClick={() => setExpandedId(expanded ? null : movement.id)} type="button">
            <span className="candidate-card-top"><span className="candidate-rank">#{rankedMovements.findIndex((item) => item.id === movement.id) + 1}</span><span className="movement-type">{presentation.type_label}</span><span className="movement-strength">{presentation.strength_label}</span></span>
            <span className="mini-preview-frame"><MovementMiniPreview chartType={chartType} color={color} movement={movement} presentation={presentation} series={itemSeries} /></span>
            <span className="candidate-series">{displayName(project, movement.series_id ?? "", presentation.series_label)}</span>
            <span className="candidate-values">{presentation.start_value_label} <span aria-hidden="true">-&gt;</span> {presentation.end_value_label}</span>
            <span className={`candidate-change ${movement.direction}`}>{movement.direction === "increase" ? "Up" : "Down"} {presentation.change_label} <i>in {formatDuration(movement.duration)}</i></span>
            <span className="candidate-time">{formatRange(movement.start_timestamp, movement.end_timestamp)}</span>
            <span className="candidate-details-hint">{expanded ? "Hide details" : "View details"}</span>
          </button>
          {expanded ? <MovementDetails movement={movement} presentation={presentation} /> : null}
          <button className={selectedHighlight ? "candidate-select selected" : "candidate-select"} disabled={pending} onClick={() => void (async () => {
            if (selectedHighlight) {
              await mutate((current) => deleteProjectHighlight(projectId, selectedHighlight.id, current.revision), "Highlight removed.");
              if (expandedCopyId === selectedHighlight.id) setExpandedCopyId(null);
              return;
            }
            const result = await mutate((current) => selectDetectedHighlight(projectId, current.revision, movement.id), "Highlight added with a default title.");
            const created = result?.project.highlights?.find((item) => item.movement_id === movement.id);
            if (created) setExpandedCopyId(created.id);
          })()} type="button">{selectedHighlight ? "Remove highlight" : "Add highlight"}</button>
          {selectedHighlight ? <StoryMomentCopyEditor activityLabel={pending ? status : undefined}
            draftKey={`${projectId}:${selectedHighlight.id}`}
            activeCopy={selectedHighlight.active_copy}
            aiOptions={selectedHighlight.ai_copy_options ?? []}
            defaultOptions={selectedHighlight.default_copy_options ?? []}
            disabled={pending}
            expanded={expandedCopyId === selectedHighlight.id}
            kind="movement"
            onExpandedChange={(value) => setExpandedCopyId(value ? selectedHighlight.id : null)}
            onGenerate={() => requestAiAction((current) => generateStoryMomentAiCopy(projectId, selectedHighlight.id, current.revision), "AI title alternatives created. Current title was kept.")}
            onSave={async (text) => Boolean(await mutate((current) => overrideStoryMomentCopy(projectId, selectedHighlight.id, current.revision, text), "Manual title saved."))}
            onSelect={async (optionId) => { await mutate((current) => selectStoryMomentCopy(projectId, selectedHighlight.id, current.revision, optionId), "Active title updated."); }}
          /> : null}
        </article>;
      })}</div> : <div className="empty-story-state"><h2>No meaningful movements here</h2><p>Try another series or add a movement manually.</p></div>}
      {filteredMovements.length > visibleCount ? <button className="secondary-action show-more" onClick={() => setVisibleCount((value) => value + CARD_LIMIT)} type="button">Show more</button> : null}
      <details className="manual-highlight-disclosure"><summary>Create a manual movement highlight</summary><p className="hint">Choose the series and exact start and end times. The matching values and change will update automatically.</p><ManualHighlightForm disabled={pending} onCreate={async (payload) => { const result = await mutate((current) => createManualHighlight(projectId, {...payload, expected_revision: current.revision}), "Manual highlight added with a default title."); const created = result?.project.highlights?.filter((item) => item.source === "manual").at(-1); if (created) setExpandedCopyId(created.id); }} series={series} /></details>
      {highlights.some((item) => item.source === "manual" || !rankedMovements.some((movement) => findSelectedMovement([item], movement))) ? <div className="manual-story-moments"><h2>Other saved highlights</h2>{highlights.filter((item) => item.source === "manual" || !rankedMovements.some((movement) => findSelectedMovement([item], movement))).map((item) => <article className="manual-story-moment" id={`story-${item.id}`} key={item.id}><div><strong>{displayName(project, item.series_id, "Movement")}</strong><small>{formatRange(item.start_timestamp, item.end_timestamp)} / {formatSigned(item.signed_change)}</small></div><StoryMomentCopyEditor activityLabel={pending ? status : undefined} draftKey={`${projectId}:${item.id}`} activeCopy={item.active_copy} aiOptions={item.ai_copy_options ?? []} defaultOptions={item.default_copy_options ?? []} disabled={pending} expanded={expandedCopyId === item.id} kind="movement" onExpandedChange={(value) => setExpandedCopyId(value ? item.id : null)} onGenerate={() => requestAiAction((current) => generateStoryMomentAiCopy(projectId, item.id, current.revision), "AI title alternatives created. Current title was kept.")} onSave={async (text) => Boolean(await mutate((current) => overrideStoryMomentCopy(projectId, item.id, current.revision, text), "Manual title saved."))} onSelect={async (optionId) => { await mutate((current) => selectStoryMomentCopy(projectId, item.id, current.revision, optionId), "Active title updated."); }} /></article>)}</div> : null}
    </section> : <ResearchPanel lockMessage={researchLocked ? (planLoading
      ? "Checking your plan..." : usage?.plan === "free" ? "New AI Research is available on Pro. You can still use saved events."
      : "Research access is unavailable. Check your account and try again.") : undefined} activityLabel={pending ? status : undefined} events={researchEvents} expandedCopyId={expandedCopyId} movements={rankedMovements} pending={pending} project={project} research={research} scope={researchScope} setExpandedCopyId={setExpandedCopyId} setScope={setResearchScope} visibleCount={researchVisibleCount} onShowMore={() => setResearchVisibleCount((value) => value + 8)} onDiscover={async (refresh) => { const succeeded = await requestAiAction((current) => discoverProjectResearchHighlights(projectId, current.revision, researchScope, refresh), refresh ? "Research refreshed." : "Strong external events found.", true, "Researching external events..."); if (succeeded) setResearchVisibleCount(8); }} onGenerateCopy={(id) => requestAiAction((current) => generateStoryMomentAiCopy(projectId, id, current.revision), "AI title alternatives created. Current title was kept.", false, "Generating AI titles...")} onSaveCopy={async (id, text) => Boolean(await mutate((current) => overrideStoryMomentCopy(projectId, id, current.revision, text), "Manual title saved."))} onSelectCopy={async (id, optionId) => { await mutate((current) => selectStoryMomentCopy(projectId, id, current.revision, optionId), "Active title updated."); }} onSelect={async (event, selected) => { const result = await mutate((current) => setProjectResearchHighlightSelected(projectId, event.id, current.revision, selected), selected ? "Research event added with a cited title." : "Research event removed."); if (result && selected) setExpandedCopyId(event.id); }} />}

    </div><aside className="story-sidebar" aria-label="Your story overview">
    <SelectedStoryRail highlights={highlights} project={project} research={selectedResearch} onEditHighlight={editHighlight} onEdit={(id, type) => {
      setTab(type === "research" ? "research" : "movements");
      if (type === "manual") {
        editHighlight(id, type);
        return;
      }
      setSeriesFilter("all");
      setVisibleCount(rankedMovements.length);
      setResearchVisibleCount(researchEvents.length);
      setExpandedCopyId(id);
      setEditTarget(id);
    }} onRemoveMovement={async (id) => { await mutate((current) => deleteProjectHighlight(projectId, id, current.revision), "Highlight removed."); }} onRemoveResearch={async (id) => { await mutate((current) => setProjectResearchHighlightSelected(projectId, id, current.revision, false), "Research event removed."); }} pending={pending} />
    </aside></div>
    {project.project.generated_text?.length ? <details className="legacy-copy-history"><summary>Previous AI suggestions</summary><div>{project.project.generated_text.map((record) => <article key={record.id}><small>{record.generation_mode === "fact" ? "Default history" : record.generation_mode === "research" ? "Research history" : "AI history"}</small><span>{record.generated_text.highlight_text}</span></article>)}</div></details> : null}
    <section className="story-continue-bar"><div><strong>Selected highlights: {selectedCount}</strong><span>Saved to this project. You can also continue without highlights.</span></div><Link className="command-link" href={`/projects/${projectId}/design`}>Continue to design</Link></section>
    {aiContextOpen ? <AiContextDialog
      context={aiContextDraft}
      deferred={Boolean(deferredAiAction)}
      disabled={pending}
      onCancel={() => { setAiContextOpen(false); setDeferredAiAction(null); }}
      onChange={setAiContextDraft}
      onRemove={project.project.ai_context ? () => void saveAiContext(null) : undefined}
      onSave={() => void saveAiContext(aiContextDraft)}
    /> : null}
  </section>;
}

function AiContextDialog({context, deferred, disabled, onCancel, onChange, onRemove, onSave}: {context: string; deferred: boolean; disabled: boolean; onCancel: () => void; onChange: (value: string) => void; onRemove?: () => void; onSave: () => void}) {
  return <div className="ai-context-backdrop"><section aria-labelledby="ai-context-title" aria-modal="true" className="ai-context-dialog" role="dialog">
    <p className="eyebrow">AI context</p>
    <h2 id="ai-context-title">What is this data about?</h2>
    <p>Give AI one short, plain-language description. Plotize will keep using it for titles and research.</p>
    <label className="field"><span>What is this data about?</span><input autoFocus maxLength={300} onChange={(event) => onChange(event.target.value)} placeholder="Bitcoin price in USD" type="text" value={context} /></label>
    <div className="ai-context-actions">
      {onRemove ? <button className="text-action danger" disabled={disabled} onClick={onRemove} type="button">Remove</button> : <span />}
      <button className="secondary-action" disabled={disabled} onClick={onCancel} type="button">Cancel</button>
      <button className="primary-action" disabled={disabled || !context.trim()} onClick={onSave} type="button">{deferred ? "Save and continue" : "Save"}</button>
    </div>
  </section></div>;
}

function ResearchPanel({activityLabel, lockMessage, events, expandedCopyId, movements, onDiscover, onGenerateCopy, onSaveCopy, onSelect, onSelectCopy, onShowMore, pending, project, research, scope, setExpandedCopyId, setScope, visibleCount}: {activityLabel?: string; lockMessage?: string; events: ResearchEvent[]; expandedCopyId: string | null; movements: Movement[]; onDiscover: (refresh: boolean) => Promise<void>; onGenerateCopy: (id: string) => Promise<boolean>; onSaveCopy: (id: string, text: string) => Promise<boolean>; onSelect: (event: ResearchEvent, selected: boolean) => Promise<void>; onSelectCopy: (id: string, optionId: string) => Promise<void>; onShowMore: () => void; pending: boolean; project: ProjectRead; research: ResearchHighlightList | null; scope: "timeframe" | "movements" | "both"; setExpandedCopyId: (id: string | null) => void; setScope: (value: "timeframe" | "movements" | "both") => void; visibleCount: number}) {
  const capability = research?.capability;
  const hasSearched = Boolean(project.project.research_cache_updated_at);
  if (!lockMessage && !capability?.enabled && !events.length) return <section className="premium-lock-panel" id="research-candidates" aria-labelledby="research-tab" role="tabpanel"><span className="premium-spark">AI Research</span><h2>Find relevant external events <InfoTooltip label="AI Research help" content="AI Research searches for relevant external events related to your data. Results may cover the wider timeframe, not only detected movements, so review what you want to use." /></h2><p>Add cited context to your chart when research is available.</p><span className="premium-badge">Premium</span><small>{capability?.reason ?? "Research is unavailable."}</small></section>;
  return <section className="story-source-panel research-source-panel" id="research-candidates" aria-labelledby="research-tab" role="tabpanel">
    {lockMessage ? <div className="inline-warning"><p>{lockMessage}</p><Link href="/pricing">Compare plans</Link></div> : !capability?.enabled ? <p>{capability?.reason ?? "Research is unavailable."}</p> : <div className="research-discovery"><div><p className="eyebrow">AI Research / Premium</p><h2>Find relevant external events <InfoTooltip label="AI Research help" content="AI Research searches for concrete, dated events related to your data. Results can cover the full timeframe or focus around movements, and every event should be reviewed before use." /></h2><p>Find dated events, check their sources, and add the ones that matter.</p></div><label className="field"><span>Search focus</span><select value={scope} onChange={(event) => setScope(event.target.value as typeof scope)}><option value="both">Entire timeframe + major movements</option><option value="timeframe">Entire chart timeframe</option><option value="movements">Around major movements</option></select></label><div className="research-actions"><button className="primary-action" disabled={pending} onClick={() => void onDiscover(false)} type="button">{pending ? "Searching..." : hasSearched ? "Search this focus" : "Find relevant events"}</button>{hasSearched ? <button className="secondary-action" disabled={pending} onClick={() => void onDiscover(true)} type="button">Refresh research</button> : null}</div></div>}
    {events.length ? <><div className="movement-card-grid research-card-grid">{events.slice(0, visibleCount).map((event) => {
      const citationById = (sourceId?: string | null) => event.citations.find((item) => item.id === sourceId);
      const citation = citationById(event.primary_source_id) ?? event.citations[0];
      const eventEvidenceSource = citationById(event.event_evidence_source_id) ?? citation;
      const dateEvidenceSource = citationById(event.date_evidence_source_id) ?? citation;
      const nearbyMovementId = event.nearby_movement_ids?.[0];
      const nearby = nearbyMovementId ? movements.find((movement) => movement.id === nearbyMovementId) : undefined;
      return <article className={`research-event-card${event.selected ? " selected" : ""}`} data-research-id={event.id} id={event.selected ? `story-${event.id}` : undefined} key={event.id}><div className="candidate-card-top"><span className="research-kind">External event</span><span className="movement-strength">{relevanceLabel(event.relevance)}</span></div><time>{formatEventDate(event.start_timestamp)}</time><h3>{event.headline}</h3>{hasDistinctResearchSummary(event) ? <p className="research-event-summary">{event.summary}</p> : null}<div className="research-source"><a href={citation?.url} rel="noreferrer" target="_blank">{citation?.publisher ?? "Source"}</a><span>{event.citations.length} {event.citations.length === 1 ? "source" : "sources"}</span></div>{event.movement_relation && nearby ? <p className="nearby-movement">{formatMovementRelation(event.movement_relation.time_difference_seconds)} a selected movement. Potential context only; no causal relationship is inferred.</p> : null}<details className="research-evidence"><summary>Sources and evidence</summary>{event.evidence ? <div><strong>Event evidence / {eventEvidenceSource?.publisher ?? "Source"}</strong><p>{event.evidence}</p></div> : null}{event.date_evidence ? <div><strong>Date evidence / {dateEvidenceSource?.publisher ?? "Source"}</strong><p>{event.date_evidence}</p></div> : null}<ul>{event.citations.map((item) => <li key={item.id ?? item.url}><a href={item.url} rel="noreferrer" target="_blank">{item.publisher}: {item.title}</a>{item.publication_date ? <small>Published {formatEventDate(item.publication_date)}</small> : null}</li>)}</ul></details><button className={event.selected ? "candidate-select selected" : "candidate-select"} disabled={pending} onClick={() => void onSelect(event, !event.selected)} type="button">{event.selected ? "Remove event" : "Add event"}</button>{event.selected ? <StoryMomentCopyEditor activityLabel={activityLabel} draftKey={`${project.project.project_id}:${event.id}`} activeCopy={event.active_copy} aiOptions={event.ai_copy_options ?? []} disabled={pending} expanded={expandedCopyId === event.id} kind="research" aiLocked={Boolean(lockMessage) || !capability?.enabled} onExpandedChange={(value) => setExpandedCopyId(value ? event.id : null)} onGenerate={() => onGenerateCopy(event.id)} onSave={(text) => onSaveCopy(event.id, text)} onSelect={(optionId) => onSelectCopy(event.id, optionId)} /> : null}</article>;
    })}</div>{events.length > visibleCount ? <button className="secondary-action show-more" onClick={onShowMore} type="button">Show more</button> : null}</> : <div className="empty-story-state"><h2>{hasSearched ? "No strong external events were found for this timeframe." : "No research yet"}</h2><p>{hasSearched ? "Try another search focus, edit the AI context, or refresh the search. Weak history pages are not shown as events." : "Choose a search focus, then review and select the events you want to feature."}</p></div>}
  </section>;
}

function SelectedStoryRail({highlights, onEdit, onEditHighlight, onRemoveMovement, onRemoveResearch, pending, project, research}: {highlights: NonNullable<ProjectRead["project"]["highlights"]>; onEdit: (id: string, type: HighlightSource) => void; onEditHighlight: (id: string, type: HighlightSource) => void; onRemoveMovement: (id: string) => Promise<void>; onRemoveResearch: (id: string) => Promise<void>; pending: boolean; project: ProjectRead; research: ResearchEvent[]}) {
  const items = [
    ...highlights.filter((item) => item.enabled).map((item) => ({id: item.id, type: "movement" as const, timestamp: item.presentation_override?.start_timestamp ?? item.start_timestamp, original: item.start_timestamp, adjusted: Boolean(item.presentation_override), label: displayName(project, item.series_id, "Movement"), fact: "Data movement", copy: item.active_copy?.text ?? ""})),
    ...research.map((item) => ({id: item.id, type: "research" as const, timestamp: item.presentation_override?.start_timestamp ?? item.start_timestamp, original: item.start_timestamp, adjusted: Boolean(item.presentation_override), label: item.headline, fact: "Cited event", copy: item.active_copy?.text ?? ""})),
    ...(project.project.custom_highlights ?? []).filter((item) => item.enabled).map((item) => ({id: item.id, type: "manual" as const, timestamp: item.presentation_override?.start_timestamp ?? item.start_timestamp, original: item.start_timestamp, adjusted: Boolean(item.presentation_override), label: (item.presentation_override ? item.presentation_override.series_ids?.[0] : item.series_id) ? displayName(project, (item.presentation_override ? item.presentation_override.series_ids?.[0] : item.series_id)!, "Custom highlight") : "Custom highlight", fact: "Custom highlight", copy: item.active_copy.text})),
  ].sort((left, right) => Date.parse(left.timestamp) - Date.parse(right.timestamp) || left.id.localeCompare(right.id));
  return <section className="selected-story-rail" id="your-story" aria-label="Selected story moments">
    <div className="section-heading"><div><p className="eyebrow">Your story</p><h2 aria-label="Selected highlights">Selected highlights <span>{items.length}</span></h2></div><p>In date order</p></div>
    {items.length ? <ol>{items.map((item, index) => <li data-story-id={item.id} data-story-type={item.type} key={item.id}>
      <span className={`story-index ${item.type}`}>{index + 1}</span><time dateTime={item.timestamp}>{formatShortDate(item.timestamp)}</time>
      <span><strong>{item.label}</strong><small>{item.type === "research" ? "External event / Premium" : item.fact}</small><q>{item.copy || "Title not set"}</q>
        {item.adjusted ? <small className="presentation-override-notice">Display timing adjusted. {item.type === "research" ? "Researched event" : "Original highlight"}: {formatEventDate(item.original)}</small> : null}
      </span>
      <span className="story-rail-actions">
        {item.type !== "manual" ? <button disabled={pending} onClick={() => onEdit(item.id, item.type)} type="button">Edit title</button> : null}
        <button onClick={() => onEditHighlight(item.id, item.type)} type="button">Edit highlight</button>
        <button aria-label={`Remove ${item.label}`} disabled={pending} onClick={() => void (item.type === "research" ? onRemoveResearch(item.id) : onRemoveMovement(item.id))} type="button">Remove</button>
      </span>
    </li>)}</ol> : <div className="story-empty"><strong>Start with a moment</strong><p>Add a movement or a custom highlight, or choose a research event.</p></div>}
  </section>;
}

function CustomHighlightForm({draft, disabled, series, project, onCancel, onSave}: {draft: CustomDraft; disabled: boolean; series: NonNullable<ProjectRead["project"]["selected_series"]>; project: ProjectRead; onCancel: () => void; onSave: (draft: CustomDraft) => Promise<void>}) {
  const [value, setValue] = useState(draft);
  const [error, setError] = useState<string | null>(null);
  const saving = useRef(false);
  const timestamps = series.filter((item) => draft.id || !value.seriesId || item.source === value.seriesId).flatMap((item) => item.points.map((point) => point.timestamp)).sort();
  const minimum = utcField(timestamps[0]);
  const maximum = utcField(timestamps.at(-1)!);
  const update = (key: keyof CustomDraft, next: string) => { setValue((current) => ({...current, [key]: next})); setError(null); };
  return <form aria-label={draft.source && draft.source !== "manual" ? "Edit highlight" : "Custom highlight"} id="story-custom-editor" className="custom-highlight-form" noValidate onSubmit={(event) => void (async () => {
    event.preventDefault();
    if (saving.current || disabled) return;
    if (!value.title.trim()) { setError("Enter a title for your highlight."); return; }
    const start = Date.parse(`${value.start}Z`), end = Date.parse(`${value.end}Z`);
    if (!Number.isFinite(start) || !Number.isFinite(end)) { setError("Choose a valid Start and End."); return; }
    if (start > end) { setError("Start must be before or equal to End."); return; }
    if (start < Date.parse(timestamps[0]) || end > Date.parse(timestamps.at(-1)!)) { setError("Choose dates within the displayed data range."); return; }
    saving.current = true;
    try { await onSave(value); } finally { saving.current = false; }
  })()}>
    <div className="section-heading"><h3>{draft.id ? "Edit highlight" : "Custom highlight"}</h3><button className="secondary-action" disabled={disabled} type="button" onClick={onCancel}>Cancel</button></div>
    {draft.original ? <div className="highlight-original-details"><p>{draft.source === "research" ? "Researched event" : "Original highlight"}: {formatRange(utcIso(draft.original.start), utcIso(draft.original.end))}</p><p>{draft.source === "research" ? "This changes where the highlight appears. The researched event date and sources stay unchanged." : draft.source === "movement" ? "This changes the highlighted interval, not the original movement values or statistics." : "Your original time range is kept so you can restore it."}</p><button className="text-action" disabled={disabled} type="button" onClick={() => { const original = draft.original!; setValue((current) => ({...current, start: original.start, end: original.end, seriesId: original.seriesIds.length > 1 ? "__multiple" : original.seriesIds[0] ?? "", multipleSeriesIds: original.seriesIds})); setError(null); }}>Restore original timing</button><small>Save to apply the restored timing and series.</small></div> : null}
    <label className="field"><span>Title</span><textarea aria-label="Title" rows={2} maxLength={500} value={value.title} placeholder="Custom highlight text" onChange={(event) => update("title", event.target.value)} disabled={disabled} /></label>
    <div className="custom-highlight-dates">{(["start", "end"] as const).map((key) => <label className="field" key={key}><span>{key === "start" ? "Start" : "End"} (UTC)</span><input type="datetime-local" step="any" min={minimum} max={maximum} required value={value[key]} disabled={disabled} onChange={(event) => update(key, event.target.value)} /></label>)}</div>
    {series.length > 1 ? <label className="field"><span>Series (optional)</span><select value={value.seriesId} disabled={disabled} onChange={(event) => update("seriesId", event.target.value)}><option value="">Whole chart</option>{value.seriesId === "__multiple" ? <option value="__multiple">Current series ({value.multipleSeriesIds?.length})</option> : null}{series.map((item) => <option key={item.source} value={item.source}>{displayName(project, item.source, item.label)}</option>)}</select></label> : null}
    <p className="hint">{formatRange(timestamps[0], timestamps.at(-1)!)}. Dates are in UTC.</p>
    {error ? <p role="alert" className="inline-error">{error}</p> : null}
    <button className="primary-action" disabled={disabled} type="submit">{disabled ? "Saving..." : draft.id ? "Save highlight" : "Add to your story"}</button>
  </form>;
}

function MovementDetails({movement, presentation}: {movement: Movement; presentation: Presentation}) {
  return <dl className="candidate-detail-grid"><div className="candidate-explanation"><dt>Why this moment</dt><dd>{presentation.reason}</dd></div><div><dt>Series</dt><dd>{presentation.series_label}</dd></div><div><dt>Start</dt><dd>{formatEventDate(movement.start_timestamp)}</dd></div><div><dt>End</dt><dd>{formatEventDate(movement.end_timestamp)}</dd></div><div><dt>Start value</dt><dd>{presentation.start_value_label}</dd></div><div><dt>End value</dt><dd>{presentation.end_value_label}</dd></div><div><dt>Absolute change</dt><dd>{presentation.change_label}</dd></div><div><dt>Relative change</dt><dd>{movement.relative_change == null ? "Not meaningful" : `${formatSigned(movement.relative_change * 100)}%`}</dd></div><div><dt>Duration</dt><dd>{formatDuration(movement.duration)}</dd></div></dl>;
}

function ManualHighlightForm({series, disabled, onCreate}: {series: NonNullable<ProjectRead["project"]["selected_series"]>; disabled: boolean; onCreate: (payload: {series_id: string; start_timestamp: string; end_timestamp: string}) => Promise<void>}) {
  const [seriesId, setSeriesId] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  return <div className="form-grid"><label className="field"><span>Series</span><select value={seriesId} onChange={(event) => setSeriesId(event.target.value)}><option value="">Choose a series</option>{series.map((item) => <option key={item.source} value={item.source}>{item.label}</option>)}</select></label><UtcInput label="Start timestamp" value={start} onChange={setStart} /><UtcInput label="End timestamp" value={end} onChange={setEnd} /><button className="secondary-action" disabled={disabled || !seriesId || !start || !end} onClick={() => void onCreate({series_id: seriesId, start_timestamp: utcIso(start), end_timestamp: utcIso(end)})} type="button">Add manual highlight</button></div>;
}

function UtcInput({label, value, onChange}: {label: string; value: string; onChange: (value: string) => void}) { return <label className="field"><span>{label} (UTC)</span><input type="datetime-local" value={value} onChange={(event) => onChange(event.target.value)} /></label>; }

function findSelectedMovement(highlights: NonNullable<ProjectRead["project"]["highlights"]>, movement: Movement) { return highlights.find((item) => item.movement_id === movement.id || (!item.movement_id && item.source === "detected" && item.series_id === movement.series_id && item.start_timestamp === movement.start_timestamp && item.end_timestamp === movement.end_timestamp)); }
function sortMovements(values: Movement[], order: MovementSort): Movement[] { const indexed = values.map((item, index) => ({item, index})); indexed.sort((left, right) => order === "chronological" ? Date.parse(left.item.start_timestamp) - Date.parse(right.item.start_timestamp) || left.item.id.localeCompare(right.item.id) : order === "largest" ? right.item.absolute_change - left.item.absolute_change || left.index - right.index : order === "fastest" ? durationSeconds(left.item.duration) - durationSeconds(right.item.duration) || left.index - right.index : left.index - right.index); return indexed.map(({item}) => item); }
function seriesColor(project: ProjectRead, id: string, index: number): string { return project.project.design_profile.series_styles?.[id]?.color ?? PALETTE[Math.max(0, index) % PALETTE.length]!; }
function displayName(project: ProjectRead, id: string, fallback: string): string { return project.project.design_profile.series_styles?.[id]?.display_name ?? project.project.selected_series?.find((item) => item.source === id)?.label ?? fallback; }
function hasDistinctResearchSummary(event: ResearchEvent): boolean {
  const normalize = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  const summary = normalize(event.summary);
  return Boolean(summary) && summary !== normalize(event.headline);
}
function relevanceLabel(value: number): string { return value >= 0.8 ? "High relevance" : "Relevant"; }
function formatMovementRelation(seconds: number): string { const absolute = Math.abs(seconds); if (absolute < 86400) return "Occurred on the same day as"; const days = Math.max(1, Math.round(absolute / 86400)); return `Occurred ${days} ${days === 1 ? "day" : "days"} ${seconds < 0 ? "before" : "after"}`; }
function formatRange(start: string, end: string): string {
  const first = new Date(start), second = new Date(end);
  if (first.toISOString().slice(0, 10) !== second.toISOString().slice(0, 10)) return `${formatEventDate(start)} - ${formatEventDate(end)}`;
  const time = new Intl.DateTimeFormat(undefined, {hour: "2-digit", minute: "2-digit", timeZone: "UTC"});
  return `${formatEventDate(start)} / ${time.format(first)}-${time.format(second)} UTC`;
}
function formatEventDate(value: string): string { const date = new Date(value); return Number.isNaN(date.valueOf()) ? value : new Intl.DateTimeFormat(undefined, {dateStyle: "medium", timeZone: "UTC"}).format(date); }
function formatShortDate(value: string): string { const date = new Date(value); return Number.isNaN(date.valueOf()) ? value : new Intl.DateTimeFormat(undefined, {day: "numeric", month: "short", timeZone: "UTC"}).format(date); }
function formatSigned(value: number): string { return `${value >= 0 ? "+" : ""}${Number(value.toFixed(2))}`; }
function durationSeconds(value: string): number { const match = /^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$/.exec(value); return match ? Number(match[1] ?? 0) * 86400 + Number(match[2] ?? 0) * 3600 + Number(match[3] ?? 0) * 60 + Number(match[4] ?? 0) : Number.MAX_SAFE_INTEGER; }
function formatDuration(value: string): string { const seconds = durationSeconds(value); if (!Number.isFinite(seconds)) return value; const parts = [[Math.floor(seconds / 86400), "day"], [Math.floor(seconds % 86400 / 3600), "hour"], [Math.floor(seconds % 3600 / 60), "minute"]] as const; const visible = parts.filter(([amount]) => amount > 0).slice(0, 2); return visible.length ? visible.map(([amount, unit]) => `${amount} ${unit}${amount === 1 ? "" : "s"}`).join(" ") : `${Math.floor(seconds)} seconds`; }
function utcIso(value: string): string { return new Date(`${value}Z`).toISOString(); }
function utcField(value: string): string { return new Date(value).toISOString().slice(0, -1); }
function messageFor(reason: unknown): string { return reason instanceof ApiRequestError || reason instanceof Error ? reason.message : "The request could not be completed."; }
