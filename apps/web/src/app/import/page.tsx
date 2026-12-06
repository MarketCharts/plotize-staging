"use client";

import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {useAccountUsage} from "@/lib/api/usage";
import { InfoTooltip } from "@/components/InfoTooltip";
import { LoadingStatus } from "@/components/LoadingStatus";
import { WorkspaceHeader } from "@/components/WorkspaceHeader";
import {sampleTable} from "@/lib/marketing";

import {
  createCsvFilesProject,
  commitImport,
  resumeImport,
  saveImportSelection,
  createCsvProject,
  createPolymarketProject,
  createTableProject,
  getPolymarketRange,
  ImportRequestError,
  previewPolymarket,
  reviewCsv,
  reviewCsvFiles,
  reviewTable,
  type ImportReview,
  type PolymarketImport,
  type PolymarketPreview,
} from "@/lib/api/imports";

type SourceKind = "csv" | "csv-files" | "table" | "polymarket";
type InputFormat = "single" | "wide" | "long" | "static";
type Unit = "probability" | "percent" | "currency" | "number" | "custom";
const currencyCodes = [
  "USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "CNY", "INR",
  "SEK", "NOK", "DKK", "PLN", "CZK",
];

const sourceLabels: Record<SourceKind, string> = {
  csv: "One file",
  "csv-files": "Multiple files",
  table: "Pasted table",
  polymarket: "Polymarket URL",
};

const sourceDescriptions: Record<SourceKind, {title: string; detail: string}> = {
  csv: {title: "One file", detail: "CSV, TSV or TXT"},
  "csv-files": {title: "Multiple files", detail: "Combine separate series"},
  table: {title: "Paste a table", detail: "From a spreadsheet or document"},
  polymarket: {title: "Polymarket", detail: "Start with an event link"},
};

export default function ImportPage() {
  const router = useRouter();
  const {usage, hosted, loading: planLoading} = useAccountUsage();
  const canFetchMarkets = hosted === false || (usage?.plan === "pro" && !usage.suspended);
  const [source, setSource] = useState<SourceKind>("csv");
  const [csvFiles, setCsvFiles] = useState<File[]>([]);
  const [tableText, setTableText] = useState("");
  const [polymarket, setPolymarket] = useState({
    url: "",
    outcome: "yes",
    start: "",
    end: "",
  });
  const [polymarketPreview, setPolymarketPreview] = useState<PolymarketPreview | null>(null);
  const [selectedMarketIds, setSelectedMarketIds] = useState<string[]>([]);
  const [rangeMessage, setRangeMessage] = useState<string | null>(null);
  const [review, setReview] = useState<ImportReview | null>(null);
  const [title, setTitle] = useState("");
  const [inputFormat, setInputFormat] = useState<InputFormat>("wide");
  const [timeColumn, setTimeColumn] = useState("");
  const [categoryColumn, setCategoryColumn] = useState("");
  const [valueColumns, setValueColumns] = useState<string[]>([]);
  const [unit, setUnit] = useState<Unit | "">("");
  const [currencyCode, setCurrencyCode] = useState("USD");
  const [currencyUnspecified, setCurrencyUnspecified] = useState(false);
  const [customLabel, setCustomLabel] = useState("");
  const [suggestionsApplied, setSuggestionsApplied] = useState(false);
  const [delimiter, setDelimiter] = useState("");
  const [headerRow, setHeaderRow] = useState("");
  const [dateFormat, setDateFormat] = useState<"" | "mdy" | "dmy">("");
  const [pending, setPending] = useState(false);
  const [loadingMessage, setLoadingMessage] = useState<string | null>(null);
  const [polymarketRefreshing, setPolymarketRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [rangePending, setRangePending] = useState(false);
  const [rangeReady, setRangeReady] = useState(false);
  const rangeSequence = useRef(0);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const exampleLoaded = useRef(false);
  useEffect(() => {
    if (exampleLoaded.current) return;
    const url = new URL(window.location.href);
    if (url.searchParams.get("example") === "wind") {
      exampleLoaded.current = true;
      setSource("table");
      setTableText(sampleTable);
      url.searchParams.delete("example");
      window.history.replaceState(null, "", url);
      return;
    }
    const requestedSource = url.searchParams.get("source");
    if (requestedSource === "polymarket" || requestedSource === "csv") {
      exampleLoaded.current = true;
      setSource(requestedSource);
      return;
    }
    const saved = sessionStorage.getItem("plotize:import-review");
    if (!saved) return;
    try {
      const previous = JSON.parse(saved) as {id:string;source:SourceKind};
      void resumeImport(previous.id).then((result) => {
        setSource(previous.source);
        setReview(result);
        setTitle(result.datasets[0]?.title || "Untitled dataset");
        applyHighConfidenceSuggestions(result,previous.source,{
          setInputFormat,setTimeColumn,setCategoryColumn,setValueColumns,
          setUnit,setCurrencyCode,setCurrencyUnspecified,
        });
        setSuggestionsApplied(true);
        const draft = result.draft_selection;
        if (draft) {
          if (typeof draft.title === "string") setTitle(draft.title);
          if (typeof draft.time_column === "string") setTimeColumn(draft.time_column);
          if (typeof draft.category_column === "string") setCategoryColumn(draft.category_column);
          if (Array.isArray(draft.value_columns)) setValueColumns(draft.value_columns.filter((v): v is string => typeof v === "string"));
          if (typeof draft.value_column === "string") setValueColumns([draft.value_column]);
          if (["single","wide","long","static"].includes(String(draft.input_format))) setInputFormat(draft.input_format as InputFormat);
          if (["probability","percent","currency","number","custom"].includes(String(draft.unit))) setUnit(draft.unit as Unit);
          setDelimiter(typeof draft.delimiter === "string" ? draft.delimiter : "");
          setHeaderRow(draft.header_row == null ? "" : String(draft.header_row));
          if (draft.date_format === "mdy" || draft.date_format === "dmy") setDateFormat(draft.date_format);
          if (draft.unit_metadata && typeof draft.unit_metadata === "object") {
            const metadata = draft.unit_metadata as Record<string,unknown>;
            if (typeof metadata.currency_code === "string") setCurrencyCode(metadata.currency_code);
            if (typeof metadata.currency_unspecified === "boolean") setCurrencyUnspecified(metadata.currency_unspecified);
            if (typeof metadata.custom_label === "string") setCustomLabel(metadata.custom_label);
          }
        }
      }).catch(() => sessionStorage.removeItem("plotize:import-review"));
    } catch { sessionStorage.removeItem("plotize:import-review"); }
  }, []);
  useEffect(() => {
    if (!review?.review_id || !unit || !valueColumns.length || pending) return;
    const id = review.review_id;
    const timer = setTimeout(() => {
      void saveImportSelection(id, {
        title:title || "Untitled dataset",input_format:inputFormat,
        time_column:timeColumn || null,category_column:categoryColumn || null,
        value_columns:valueColumns,value_column:valueColumns[0],unit,
        delimiter:delimiter || null, header_row:headerRow ? Number(headerRow) : null,
        date_format:dateFormat || null,
        unit_metadata:{currency_code:unit==="currency" && !currencyUnspecified ? currencyCode : null,
          currency_unspecified:currencyUnspecified,custom_label:unit==="custom" ? customLabel || null : null},
      }).catch((reason) => {
        if (!(reason instanceof ImportRequestError && reason.status === 422)) {
          setError("Your import choices could not be saved. Keep this page open and try again.");
        }
      });
    }, 500);
    return () => clearTimeout(timer);
  }, [review?.review_id,title,inputFormat,timeColumn,categoryColumn,valueColumns,unit,
      delimiter,headerRow,dateFormat,currencyCode,currencyUnspecified,customLabel,pending]);
  const errorNotice = useRef<HTMLDivElement>(null);
  const uploadInput = useRef<HTMLInputElement>(null);
  const titleEdited = useRef(false);

  useEffect(() => {
    if (review) {
      reviewHeading.current?.focus({preventScroll: true});
      reviewHeading.current?.scrollIntoView({block: "start"});
    }
  }, [review]);
  useEffect(() => {
    if (error) errorNotice.current?.focus();
  }, [error]);

  const columns = review?.datasets[0]?.columns ?? [];
  const selectedValueColumns = useMemo(() => new Set(valueColumns), [valueColumns]);

  function removeFile(index: number) {
    const next = csvFiles.filter((_, item) => item !== index);
    if (uploadInput.current) {
      const selection = new DataTransfer();
      next.forEach((file) => selection.items.add(file));
      uploadInput.current.files = selection.files;
    }
    setCsvFiles(next);
    setReview(null);
    setError(null);
  }

  function changeInputFormat(format: InputFormat) {
    setInputFormat(format);
    if (format !== "wide") setValueColumns((current) => current.length > 1 ? [] : current);
  }

  function changeProjectTitle(value: string) {
    titleEdited.current = true;
    setTitle(value);
  }

  function resetReview(nextSource: SourceKind) {
    setSource(nextSource);
    setReview(null);
    setPolymarketPreview(null);
    setSelectedMarketIds([]);
    setRangeMessage(null);
    setError(null);
    setTimeColumn("");
    setCategoryColumn("");
    setValueColumns([]);
    setUnit("");
    setCurrencyCode("USD");
    setCurrencyUnspecified(false);
    setCustomLabel("");
    setSuggestionsApplied(false);
    setDelimiter("");
    setHeaderRow("");
    setDateFormat("");
    setTitle("");
    titleEdited.current = false;
    rangeSequence.current += 1;
    setRangePending(false);
    setRangeReady(false);
  }

  async function preview() {
    setError(null);
    setPending(true);
    setLoadingMessage("Reviewing data...");
    try {
      let result: ImportReview;
      const parsingOptions = {
        delimiter: delimiter || null,
        header_row: headerRow ? Number(headerRow) : null,
        date_format: dateFormat || null,
      };
      if (source === "csv") {
        if (csvFiles.length !== 1) throw new Error("Choose one file to continue. Remove extra files or use Multiple files.");
        result = await reviewCsv(csvFiles[0], parsingOptions);
      } else if (source === "csv-files") {
        if (csvFiles.length < 2) throw new Error("Choose at least two files to continue.");
        result = await reviewCsvFiles(csvFiles, parsingOptions);
      } else if (source === "table") {
        if (!tableText.trim()) throw new Error("Paste a table to continue.");
        result = await reviewTable(tableText, parsingOptions);
      } else throw new Error("Use Load event to choose Polymarket markets and dates.");
      setReview(result);
      if (result.review_id) {
        sessionStorage.setItem("plotize:import-review",JSON.stringify({id:result.review_id,source}));
      }
      if (!titleEdited.current) setTitle(source === "csv-files" ? "Combined data" : result.datasets[0]?.title || "Untitled dataset");
      applyHighConfidenceSuggestions(result, source, {
        setInputFormat,
        setTimeColumn,
        setCategoryColumn,
        setValueColumns,
        setUnit,
        setCurrencyCode,
        setCurrencyUnspecified,
      });
      setSuggestionsApplied(true);
      const interpretation = result.interpretations?.[0];
      setDelimiter(String(interpretation?.parse?.delimiter ?? ""));
      setHeaderRow(String(interpretation?.parse?.header_row ?? 0));
      setDateFormat((interpretation?.parse?.date_format as "mdy" | "dmy" | null) ?? "");
    } catch (reason) {
      setError(messageFor(reason));
    } finally {
      setPending(false);
      setLoadingMessage(null);
    }
  }

  async function createProject() {
    if (!review && source !== "polymarket") return;
    setError(null);
    setPending(true);
    setLoadingMessage(source === "polymarket" ? "Refreshing market availability..." : "Creating project...");
    try {
      let project;
      if (source === "polymarket") {
        setLoadingMessage("Importing Polymarket data...");
        if (!polymarketPreview) throw new Error("Load a Polymarket event first.");
        const payload = polymarketPayload(
          polymarketPreview,
          selectedMarketIds,
          polymarket.start,
          polymarket.end,
        );
        try {
          project = await createPolymarketProject({ ...payload, title: title.trim() || polymarketPreview.event_title || "Polymarket event" });
        } catch (reason) {
          if (!(reason instanceof ImportRequestError) || reason.status !== 409) throw reason;
          setPolymarketRefreshing(true);
          setLoadingMessage("Refreshing market availability...");
          const refreshedPayload = await revalidatePolymarketForCreate();
          if (!refreshedPayload) return;
          setPolymarketRefreshing(false);
          setLoadingMessage("Importing Polymarket data...");
          project = await createPolymarketProject({ ...refreshedPayload, title: title.trim() || polymarketPreview.event_title || "Polymarket event" });
        }
      } else {
        project = await createTabularProject();
      }
      router.push(`/projects/${project.project_id}/chart`);
      sessionStorage.removeItem("plotize:import-review");
    } catch (reason) {
      setError(messageFor(reason));
    } finally {
      setPending(false);
      setPolymarketRefreshing(false);
      setLoadingMessage(null);
    }
  }

  async function createTabularProject() {
    const resolvedTitle = title.trim() || "Untitled dataset";
    if (!unit) throw new Error("Choose the unit for the selected values.");
    if (unit === "custom" && !customLabel.trim()) throw new Error("Enter a unit label for Custom.");
    const unitMetadata = {
      currency_code: unit === "currency" && !currencyUnspecified ? currencyCode : null,
      currency_unspecified: unit === "currency" && currencyUnspecified,
      custom_label: unit === "custom" ? customLabel.trim() : null,
    };
    if (source === "csv-files") {
      if (!timeColumn || valueColumns.length !== 1) {
        throw new Error("Choose one shared timestamp column and one value column.");
      }
      const selection = {
        title: resolvedTitle,
        time_column: timeColumn,
        value_column: valueColumns[0],
        unit,
        unit_metadata: unitMetadata,
        delimiter: delimiter || null,
        header_row: headerRow ? Number(headerRow) : null,
        date_format: dateFormat || null,
      };
      if (review?.review_id) return commitImport(review.review_id,selection);
      return createCsvFilesProject(csvFiles,selection);
    }
    if (!timeColumn && inputFormat !== "static") {
      throw new Error("Choose the timestamp column.");
    }
    if (!valueColumns.length) throw new Error("Choose at least one value column.");
    if (["single", "long", "static"].includes(inputFormat) && valueColumns.length !== 1) {
      throw new Error("This data shape requires exactly one value column.");
    }
    if (["long", "static"].includes(inputFormat) && !categoryColumn) {
      throw new Error("Choose the category column.");
    }
    const options = {
      title: resolvedTitle,
      input_format: inputFormat,
      time_column: timeColumn || null,
      category_column: categoryColumn || null,
      value_columns: valueColumns,
      unit,
      unit_metadata: unitMetadata,
      text: tableText,
      delimiter: delimiter || null,
      header_row: headerRow ? Number(headerRow) : null,
      date_format: dateFormat || null,
    };
    if (review?.review_id) return commitImport(review.review_id,options);
    if (source === "csv") return createCsvProject(csvFiles[0], options);
    return createTableProject(options);
  }

  function polymarketPayload(
    preview: PolymarketPreview,
    marketIds: string[],
    start: string,
    end: string,
  ): PolymarketImport {
    if (!start || !end || !marketIds.length) {
      throw new Error("Load an event, select at least one available market, and choose a valid range.");
    }
    return {
      url: preview.url,
      event_id: preview.event_id,
      preview_id: preview.preview_id,
      selected_market_ids: marketIds,
      markets: null,
      outcome: polymarket.outcome as "yes" | "no" | "both",
      start: dateTimeLocalToIso(start),
      end: dateTimeLocalToIso(end),
      max_candidates: 12,
    };
  }

  async function revalidatePolymarketForCreate(): Promise<PolymarketImport | null> {
    if (!polymarketPreview || !polymarket.start || !polymarket.end || !selectedMarketIds.length) {
      throw new Error("Load an event, select at least one available market, and choose a valid range.");
    }
    setRangeMessage("Refreshing market availability...");
    const refreshed = await previewPolymarket(polymarket.url.trim());
    const retainedMarketIds = selectedMarketIds.filter((marketId) =>
      marketSupportsOutcome(refreshed, marketId, polymarket.outcome as "yes" | "no" | "both"),
    );
    const removedMarketIds = selectedMarketIds.filter((marketId) => !retainedMarketIds.includes(marketId));
    setPolymarketPreview(refreshed);
    setSelectedMarketIds(retainedMarketIds);
    if (removedMarketIds.length) {
      setRangeMessage("Some selected markets are no longer available. Review the remaining selection.");
      return null;
    }
    const range = await getPolymarketRange({
      preview_id: refreshed.preview_id,
      selected_market_ids: retainedMarketIds,
      outcome: polymarket.outcome as "yes" | "no" | "both",
    });
    const reconciled = reconcilePolymarketRange(
      polymarket.start,
      polymarket.end,
      toDateTimeLocal(range.earliest_timestamp),
      toDateTimeLocal(range.latest_timestamp),
    );
    setPolymarket((current) => ({ ...current, start: reconciled.start, end: reconciled.end }));
    if (reconciled.changed) {
      setRangeMessage("The selected range was updated to match current market history.");
      return null;
    }
    setRangeMessage(null);
    return polymarketPayload(refreshed, retainedMarketIds, reconciled.start, reconciled.end);
  }

  async function loadPolymarketEvent() {
    if (!polymarket.url.trim()) {
      setError("Paste a Polymarket event URL first.");
      return;
    }
    setError(null);
    setRangeMessage(null);
    setPending(true);
    setLoadingMessage("Loading Polymarket data...");
    try {
      const loaded = await previewPolymarket(polymarket.url.trim());
      const outcome = polymarket.outcome as "yes" | "no" | "both";
      const retainedSelection = selectedMarketIds.filter((marketId) => marketSupportsOutcome(loaded, marketId, outcome));
      const initialSelection = retainedSelection.length || selectedMarketIds.length
        ? retainedSelection
        : availableMarketIds(loaded, outcome);
      setPolymarketPreview(loaded);
      setSelectedMarketIds(initialSelection);
      if (!titleEdited.current) setTitle(loaded.event_title);
      if (selectedMarketIds.length > retainedSelection.length) {
        setRangeMessage("Some selected markets are no longer available. Review the remaining selection.");
      }
      await refreshPolymarketRange(loaded, initialSelection, outcome);
    } catch (reason) {
      setError(messageFor(reason));
    } finally {
      setPending(false);
      setLoadingMessage(null);
    }
  }

  async function refreshPolymarketRange(
    preview: PolymarketPreview,
    marketIds: string[],
    outcome: "yes" | "no" | "both",
    refreshed = false,
  ) {
    const sequence = ++rangeSequence.current;
    setRangeReady(false);
    if (!marketIds.length) {
      setRangePending(false);
      setRangeMessage("Select at least one market to see its shared range.");
      return;
    }
    setRangePending(true);
    try {
      const range = await getPolymarketRange({
        preview_id: preview.preview_id,
        selected_market_ids: marketIds,
        outcome,
      });
      if (sequence !== rangeSequence.current) return;
      const earliest = toDateTimeLocal(range.earliest_timestamp);
      const latest = toDateTimeLocal(range.latest_timestamp);
      setPolymarket((current) => {
        const reconciled = reconcilePolymarketRange(current.start, current.end, earliest, latest);
        setRangeMessage(reconciled.changed && current.start && current.end ? "The selected range was updated to match the available market history." : null);
        return { ...current, outcome, start: reconciled.start, end: reconciled.end };
      });
      setRangeReady(true);
    } catch (reason) {
      if (sequence !== rangeSequence.current) return;
      if (!refreshed && reason instanceof ImportRequestError && reason.status === 409) {
        try {
          setRangeMessage("Refreshing market availability...");
          const currentPreview = await previewPolymarket(polymarket.url.trim());
          if (sequence !== rangeSequence.current) return;
          const retainedMarketIds = marketIds.filter((marketId) =>
            marketSupportsOutcome(currentPreview, marketId, outcome),
          );
          setPolymarketPreview(currentPreview);
          setSelectedMarketIds(retainedMarketIds);
          if (retainedMarketIds.length !== marketIds.length) {
            setRangeMessage("Some selected markets are no longer available. Review the remaining selection.");
            return;
          }
          await refreshPolymarketRange(currentPreview, retainedMarketIds, outcome, true);
          return;
        } catch (refreshError) {
          if (sequence === rangeSequence.current) setRangeMessage(messageFor(refreshError));
          return;
        }
      }
      setRangeMessage(messageFor(reason));
    } finally {
      if (sequence === rangeSequence.current) setRangePending(false);
    }
  }

  function changeOutcome(outcome: "yes" | "no" | "both") {
    setPolymarket((current) => ({ ...current, outcome }));
    if (!polymarketPreview) {
      return;
    }
    const compatible = selectedMarketIds.filter((marketId) => marketSupportsOutcome(polymarketPreview, marketId, outcome));
    setSelectedMarketIds(compatible);
    void refreshPolymarketRange(polymarketPreview, compatible, outcome);
  }

  function toggleMarket(marketId: string) {
    if (!polymarketPreview) return;
    const next = selectedMarketIds.includes(marketId)
      ? selectedMarketIds.filter((id) => id !== marketId)
      : [...selectedMarketIds, marketId];
    setSelectedMarketIds(next);
    void refreshPolymarketRange(polymarketPreview, next, polymarket.outcome as "yes" | "no" | "both");
  }

  return (
    <section className={`page-shell import-workspace import-phase2${review ? " has-review" : ""}`}>
      <WorkspaceHeader eyebrow="Step 1: New project" title="Bring in your data" description="Choose a source, then review how your columns will be used." help="You will confirm the important columns and units before continuing." />

      <div className="source-tabs import-source-choices" role="group" aria-label="Import source">
        {(Object.keys(sourceLabels) as SourceKind[]).map((kind) => (
          <button key={kind} aria-label={sourceLabels[kind]} aria-pressed={source === kind} className={source === kind ? "selected" : ""} disabled={pending} type="button" onClick={() => { if (kind !== source) resetReview(kind); }}>
            <strong>{sourceDescriptions[kind].title}</strong>
            <small>{sourceDescriptions[kind].detail}</small>
          </button>
        ))}
      </div>

      <section className="import-panel" aria-label="Source input" aria-busy={pending}>
        {source === "csv" || source === "csv-files" ? (
          <div className="import-upload">
            <Field label={source === "csv" ? "CSV file" : "CSV files"} info="Upload CSV, TSV, or TXT files from common spreadsheet and data tools. Delimiters, dates, and number formats may vary, and you do not need to rename the files first.">
              <input ref={uploadInput} disabled={pending} aria-label={source === "csv" ? "CSV file" : "CSV files"} type="file" accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values,text/plain" multiple={source === "csv-files"} onChange={(event) => { setCsvFiles(Array.from(event.target.files ?? [])); setReview(null); setError(null); }} />
            </Field>
            {!review ? <p className="hint">{source === "csv-files" ? "Choose two or more files, one series per file. They should share the same date and value column names." : "Choose a CSV, TSV or TXT file. Original column names and values are kept."}</p> : null}
            {csvFiles.length ? <ul className="import-file-list" aria-label="Selected files">{csvFiles.map((file, index) => <li key={`${file.name}-${index}`}><span><strong>{file.name}</strong><small>{new Intl.NumberFormat(undefined, {maximumFractionDigits: 1}).format(file.size / 1024)} KB</small></span><button className="text-action" disabled={pending} aria-label={`Remove ${file.name}`} onClick={() => removeFile(index)}>Remove</button></li>)}</ul> : null}
          </div>
        ) : null}
        {source === "table" ? (
          <Field label="Table text" info="Paste a table copied from a spreadsheet, document, or website. Tabs, commas, semicolons, and common date and number formats are supported.">
            <textarea disabled={pending} aria-label="Table text" rows={6} value={tableText} onChange={(event) => { setTableText(event.target.value); setReview(null); setError(null); }} placeholder="Date&#9;Category&#9;Value&#10;2026-01-01&#9;Alpha&#9;40&#10;2026-02-01&#9;Alpha&#9;52" />
          </Field>
        ) : null}
        {source === "polymarket" && !canFetchMarkets ? <div className="inline-warning">
          {planLoading ? <LoadingStatus compact label="Checking your plan..." />
            : usage?.plan === "free" ? <><p>Live Polymarket imports are available on Pro. You can still upload a CSV or try the historical market example.</p><Link href="/pricing">Compare plans</Link>{" · "}<Link href="/start?template=gpt5-market">Try the market example</Link></>
            : <p>Polymarket access is unavailable. Check your account and try again.</p>}
        </div> : null}
        {source === "polymarket" && canFetchMarkets ? (
          <PolymarketImportForm
            url={polymarket.url}
            onUrlChange={(url) => { setPolymarket((current) => ({ ...current, url })); setPolymarketPreview(null); setSelectedMarketIds([]); setRangeReady(false); rangeSequence.current += 1; setRangePending(false); setError(null); }}
            preview={polymarketPreview}
            selectedMarketIds={selectedMarketIds}
            outcome={polymarket.outcome as "yes" | "no" | "both"}
            start={polymarket.start}
            end={polymarket.end}
            pending={pending}
            rangePending={rangePending}
            rangeMessage={rangeMessage}
            onLoad={loadPolymarketEvent}
            onToggleMarket={toggleMarket}
            onSelectAll={() => {
              if (!polymarketPreview) return;
              const next = availableMarketIds(polymarketPreview, polymarket.outcome as "yes" | "no" | "both");
              setSelectedMarketIds(next);
              void refreshPolymarketRange(polymarketPreview, next, polymarket.outcome as "yes" | "no" | "both");
            }}
            onClearAll={() => { setSelectedMarketIds([]); void refreshPolymarketRange(polymarketPreview!, [], polymarket.outcome as "yes" | "no" | "both"); }}
            onOutcomeChange={changeOutcome}
            onRangeChange={(field, value) => setPolymarket((current) => ({ ...current, [field]: value }))}
          />
        ) : null}
        {source !== "polymarket" ? <div className="import-source-action"><button className={review ? "secondary-action" : "primary-action"} type="button" onClick={preview} disabled={pending || (source === "table" ? !tableText.trim() : csvFiles.length < (source === "csv-files" ? 2 : 1))}>{pending ? "Reviewing..." : review ? "Update review" : "Review data"}</button>{!review ? <span className="hint">Next: check your columns and units</span> : null}</div> : null}
        {source !== "polymarket" && !review ? <ParsingOptions pending={pending} delimiter={delimiter} setDelimiter={setDelimiter} headerRow={headerRow} setHeaderRow={setHeaderRow} dateFormat={dateFormat} setDateFormat={setDateFormat} /> : null}
      </section>

{error ? <div className="inline-error import-error" role="alert" ref={errorNotice} tabIndex={-1}><strong>We couldn&apos;t continue</strong><p>{error}</p><p>{source === "polymarket" ? "Your choices are kept. Check the event link, selected markets and dates, then try again." : "Check the file contents, selected columns or Advanced file settings, then try again."}</p></div> : null}
      {pending && loadingMessage ? <LoadingStatus label={loadingMessage} /> : null}
      {source === "polymarket" && canFetchMarkets && polymarketPreview ? <section className="review-section polymarket-create"><Field label="Project title (optional)"><input disabled={pending} value={title} onChange={(event) => changeProjectTitle(event.target.value)} placeholder={polymarketPreview.event_title} /></Field><button className="primary-action" type="button" onClick={createProject} disabled={pending || !rangeReady || rangePending || !selectedMarketIds.length || !polymarket.start || !polymarket.end || polymarket.start >= polymarket.end}>{pending ? polymarketRefreshing ? "Refreshing market availability..." : "Creating project..." : "Continue to chart selection"}</button></section> : null}
      {review ? <ReviewResults headingRef={reviewHeading} review={review} columns={columns} source={source} title={title} setTitle={changeProjectTitle} inputFormat={inputFormat} setInputFormat={changeInputFormat} timeColumn={timeColumn} setTimeColumn={setTimeColumn} categoryColumn={categoryColumn} setCategoryColumn={setCategoryColumn} valueColumns={valueColumns} selectedValueColumns={selectedValueColumns} suggestionsApplied={suggestionsApplied} toggleValue={(column) => setValueColumns((current) => source === "csv-files" || ["single", "long", "static"].includes(inputFormat) ? [column] : current.includes(column) ? current.filter((item) => item !== column) : [...current, column])} unit={unit} setUnit={setUnit} currencyCode={currencyCode} setCurrencyCode={setCurrencyCode} currencyUnspecified={currencyUnspecified} setCurrencyUnspecified={setCurrencyUnspecified} customLabel={customLabel} setCustomLabel={setCustomLabel} onCreate={createProject} pending={pending} delimiter={delimiter} setDelimiter={setDelimiter} headerRow={headerRow} setHeaderRow={setHeaderRow} dateFormat={dateFormat} setDateFormat={setDateFormat} onReparse={preview} /> : null}
    </section>
  );
}

function PolymarketImportForm(props: {
  url: string;
  onUrlChange: (value: string) => void;
  preview: PolymarketPreview | null;
  selectedMarketIds: string[];
  outcome: "yes" | "no" | "both";
  start: string;
  end: string;
  pending: boolean;
  rangePending: boolean;
  rangeMessage: string | null;
  onLoad: () => void;
  onToggleMarket: (marketId: string) => void;
  onSelectAll: () => void;
  onClearAll: () => void;
  onOutcomeChange: (outcome: "yes" | "no" | "both") => void;
  onRangeChange: (field: "start" | "end", value: string) => void;
}) {
  const { preview, outcome } = props;
  const [search, setSearch] = useState("");
  const available = preview ? availableMarketIds(preview, outcome) : [];
  const earliest = preview && props.start && props.end ? rangeBounds(preview, props.selectedMarketIds, outcome)?.earliest : undefined;
  const latest = preview && props.start && props.end ? rangeBounds(preview, props.selectedMarketIds, outcome)?.latest : undefined;
  return <div className="polymarket-import-flow">
    <div className="polymarket-url-row"><Field label="Polymarket event URL"><input disabled={props.pending} value={props.url} onChange={(event) => props.onUrlChange(event.target.value)} placeholder="https://polymarket.com/event/..." /></Field><button className="primary-action" type="button" onClick={props.onLoad} disabled={props.pending}>{props.pending ? "Loading event..." : "Load event"}</button></div>
    {preview ? <>
      <section className="polymarket-event-summary"><p className="eyebrow">Event loaded</p><h2>{preview.event_title}</h2><p>{available.length ? `${available.length} available markets. Choose the ones to include.` : "No markets support this outcome selection. Try another outcome."}</p></section>
      <div className="polymarket-selection-grid">
        <section className="polymarket-selection"><div className="selection-heading"><div><h2>Choose markets</h2><p className="hint">{props.selectedMarketIds.length} selected · Top 10 by current Yes probability</p></div><div><button className="text-action" disabled={props.pending} type="button" onClick={props.onSelectAll}>Select all</button><button className="text-action" disabled={props.pending} type="button" onClick={props.onClearAll}>Clear all</button></div></div><input className="market-search" disabled={props.pending} type="search" value={search} placeholder="Search markets" onChange={(event) => setSearch(event.target.value)} aria-label="Search markets" /><div className="market-list">{preview.markets.filter((market) => market.label.toLowerCase().includes(search.toLowerCase())).map((market) => { const supported = marketSupportsOutcome(preview, market.market_id, outcome); const reason = supported ? null : marketOutcomeReason(market, outcome); return <label className={!supported ? "market-option disabled" : "market-option"} key={market.market_id}><input type="checkbox" checked={props.selectedMarketIds.includes(market.market_id)} disabled={props.pending || !supported} onChange={() => props.onToggleMarket(market.market_id)} /><span>{market.label}</span>{reason ? <small>{reason}</small> : null}</label>; })}{preview.markets.every((market) => !market.label.toLowerCase().includes(search.toLowerCase())) ? <p className="hint market-empty">No markets match your search.</p> : null}</div></section>
        <div className="polymarket-options">
          <section className="polymarket-selection"><h2>Choose outcome</h2><div className="outcome-options" role="radiogroup" aria-label="Outcome">{(["yes", "no", "both"] as const).map((value) => <label key={value}><input disabled={props.pending} type="radio" name="polymarket-outcome" checked={outcome === value} onChange={() => props.onOutcomeChange(value)} /> {value === "both" ? "Both" : value[0].toUpperCase() + value.slice(1)}</label>)}</div></section>
          <section className="polymarket-selection"><h2>Choose dates</h2>{props.rangePending ? <LoadingStatus compact label="Checking available dates..." /> : null}{earliest && latest ? <><p className="range-summary">Available shared range: <strong>{formatRangeDate(earliest)} to {formatRangeDate(latest)}</strong></p><div className="range-presets">{rangePresets(earliest, latest).map((preset) => <button disabled={props.pending || props.rangePending} key={preset.label} type="button" className="secondary-action" onClick={() => { props.onRangeChange("start", preset.start); props.onRangeChange("end", preset.end); }}>{preset.label}</button>)}</div><div className="form-grid"><Field label="Start date and time"><input disabled={props.pending || props.rangePending} type="datetime-local" step="1" min={earliest} max={latest} value={props.start} onChange={(event) => props.onRangeChange("start", event.target.value)} /></Field><Field label="End date and time"><input disabled={props.pending || props.rangePending} type="datetime-local" step="1" min={props.start || earliest} max={latest} value={props.end} onChange={(event) => props.onRangeChange("end", event.target.value)} /></Field></div><p className="hint">Dates and times are in UTC.</p>{props.start >= props.end ? <p className="field-error">Choose an end date after the start date.</p> : null}</> : !props.rangePending ? <p className="field-error">{props.rangeMessage || "These markets do not share a date range. Remove one or more markets."}</p> : null}{props.rangeMessage && earliest && latest ? <p className="suggestion-note">{props.rangeMessage}</p> : null}</section>
        </div>
      </div>
    </> : null}
  </div>;
}

function availableMarketIds(preview: PolymarketPreview, outcome: "yes" | "no" | "both"): string[] {
  return preview.markets.filter((market) => marketSupportsOutcome(preview, market.market_id, outcome)).map((market) => market.market_id);
}

function marketSupportsOutcome(preview: PolymarketPreview, marketId: string, outcome: "yes" | "no" | "both"): boolean {
  const market = preview.markets.find((item) => item.market_id === marketId);
  if (!market) return false;
  const required = outcome === "both" ? ["yes", "no"] : [outcome];
  return required.every((label) => market.outcomes.some((item) => item.label.toLowerCase() === label && item.enabled));
}

function marketOutcomeReason(market: PolymarketPreview["markets"][number], outcome: "yes" | "no" | "both"): string {
  const required = outcome === "both" ? ["yes", "no"] : [outcome];
  const unavailable = required.map((label) => market.outcomes.find((item) => item.label.toLowerCase() === label)).find((item) => !item?.enabled);
  return unavailable?.disable_reason || `${outcome === "both" ? "Both outcomes" : outcome[0].toUpperCase() + outcome.slice(1)} are unavailable.`;
}

function rangeBounds(preview: PolymarketPreview, marketIds: string[], outcome: "yes" | "no" | "both"): { earliest: string; latest: string } | null {
  const required = outcome === "both" ? ["yes", "no"] : [outcome];
  const outcomes = marketIds.flatMap((marketId) => preview.markets.find((market) => market.market_id === marketId)?.outcomes.filter((item) => required.includes(item.label.toLowerCase()) && item.enabled) ?? []);
  if (!outcomes.length || outcomes.some((item) => !item.earliest_timestamp || !item.latest_timestamp)) return null;
  return { earliest: toDateTimeLocal(outcomes.reduce((value, item) => value > item.earliest_timestamp! ? value : item.earliest_timestamp!, outcomes[0].earliest_timestamp!)), latest: toDateTimeLocal(outcomes.reduce((value, item) => value < item.latest_timestamp! ? value : item.latest_timestamp!, outcomes[0].latest_timestamp!)) };
}

function toDateTimeLocal(value: string): string { return new Date(value).toISOString().slice(0, 19); }
function dateTimeLocalToIso(value: string): string {
  const withSeconds = value.length === 16 ? `${value}:00` : value;
  return new Date(`${withSeconds}Z`).toISOString();
}
function clampDateTime(value: string, minimum: string, maximum: string): string | null { if (!value) return null; return value < minimum ? minimum : value > maximum ? maximum : value; }
function reconcilePolymarketRange(start: string, end: string, earliest: string, latest: string): { start: string; end: string; changed: boolean } { const nextStart = clampDateTime(start, earliest, latest) || earliest; const nextEnd = clampDateTime(end, earliest, latest) || latest; const valid = nextStart < nextEnd; const resolvedStart = valid ? nextStart : earliest; const resolvedEnd = valid ? nextEnd : latest; return { start: resolvedStart, end: resolvedEnd, changed: start !== resolvedStart || end !== resolvedEnd }; }
function formatRangeDate(value: string): string { return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(new Date(`${value}Z`)); }
function rangePresets(earliest: string, latest: string): Array<{ label: string; start: string; end: string }> { const end = new Date(`${latest}Z`); const candidates = [{ label: "Full range", start: earliest }, ...[7, 30, 90].map((days) => ({ label: `Last ${days} days`, start: new Date(end.getTime() - days * 86_400_000).toISOString().slice(0, 19) })), { label: "Year to date", start: `${end.getUTCFullYear()}-01-01T00:00:00` }]; return candidates.filter((item) => item.start >= earliest && item.start < latest).map((item) => ({ ...item, end: latest })); }

function applyHighConfidenceSuggestions(
  review: ImportReview,
  source: SourceKind,
  setters: {
    setInputFormat: (value: InputFormat) => void;
    setTimeColumn: (value: string) => void;
    setCategoryColumn: (value: string) => void;
    setValueColumns: (value: string[]) => void;
    setUnit: (value: Unit) => void;
    setCurrencyCode: (value: string) => void;
    setCurrencyUnspecified: (value: boolean) => void;
  },
) {
  if (source === "polymarket") return;
  const interpretation = review.interpretations?.[0];
  if (!interpretation) return;
  if (interpretation.time) setters.setTimeColumn(interpretation.time.column);
  if (interpretation.category) setters.setCategoryColumn(interpretation.category.column);
  const selected = (interpretation.values ?? []).filter((value) => value.selected);
  if (selected.length) {
    setters.setValueColumns(source === "csv-files" ? [selected[0].column] : selected.map((value) => value.column));
    const proposedUnit = selected[0].unit;
    setters.setUnit(proposedUnit === "count" ? "number" : proposedUnit);
    if (proposedUnit === "currency") {
      if (selected[0].currency_code) setters.setCurrencyCode(selected[0].currency_code);
      setters.setCurrencyUnspecified(!selected[0].currency_code);
    }
  }
  const shape: Record<string, InputFormat> = {
    simple_time_series: "single",
    wide_time_series: "wide",
    long_time_series: "long",
    static_categorical: "static",
    ohlc_time_series: "single",
    multi_metric_time_series: "single",
  };
  if (shape[interpretation.shape]) setters.setInputFormat(shape[interpretation.shape]);
}

function ReviewResults(props: {
  headingRef: RefObject<HTMLHeadingElement | null>;
  review: ImportReview;
  columns: ImportReview["datasets"][number]["columns"];
  source: SourceKind;
  title: string;
  setTitle: (value: string) => void;
  inputFormat: InputFormat;
  setInputFormat: (value: InputFormat) => void;
  timeColumn: string;
  setTimeColumn: (value: string) => void;
  categoryColumn: string;
  setCategoryColumn: (value: string) => void;
  valueColumns: string[];
  selectedValueColumns: Set<string>;
  suggestionsApplied: boolean;
  toggleValue: (column: string) => void;
  unit: Unit | "";
  setUnit: (value: Unit | "") => void;
  currencyCode: string;
  setCurrencyCode: (value: string) => void;
  currencyUnspecified: boolean;
  setCurrencyUnspecified: (value: boolean) => void;
  customLabel: string;
  setCustomLabel: (value: string) => void;
  onCreate: () => void;
  pending: boolean;
  delimiter: string;
  setDelimiter: (value: string) => void;
  headerRow: string;
  setHeaderRow: (value: string) => void;
  dateFormat: "" | "mdy" | "dmy";
  setDateFormat: (value: "" | "mdy" | "dmy") => void;
  onReparse: () => void;
}) {
  const { review, columns } = props;
  const dataset = review.datasets[0];
  const findings = review.reviews.flatMap((item) => item.findings);
  const transformations = review.reviews.flatMap((item) => item.transformations);
  const confirmationRequired = requiresInterpretationConfirmation(props);
  const interpretationComplete = isInterpretationComplete(props);
  const numericColumns = columns.filter(isNumericColumn);
  const interpretation = review.interpretations?.[0];
  const previewColumns = [props.inputFormat !== "static" ? props.timeColumn : "", ["long", "static"].includes(props.inputFormat) ? props.categoryColumn : "", ...props.valueColumns].filter(Boolean);
  return <div className="review-results">
    <section className="review-section interpretation-section" id="import-review">
      <div className="inferred-result-heading">
        <div>
          <h2 ref={props.headingRef} tabIndex={-1}>Confirm interpretation <InfoTooltip label="Interpretation help" content="Plotize proposes how to use your table. Quickly check the shape, columns, and unit before continuing." /></h2>
          <p className="hint">Check the suggested columns and units, then continue.</p>
        </div>
        <span className={`confidence-badge ${interpretation?.confidence_state ?? "ambiguous"}`}>{confidenceLabel(interpretation?.confidence_state)}</span>
      </div>
      <h3 className="interpretation-label">Data interpretation</h3>
      <fieldset disabled={props.pending} className="import-interpretation-fields">
        <div className="import-field-group"><h3>Table layout</h3><div className="form-grid">{props.source !== "csv-files" ? <Field label="Data shape"><select aria-label="Data shape" value={props.inputFormat} onChange={(event) => props.setInputFormat(event.target.value as InputFormat)}><option value="wide">Multi-series / wide</option><option value="long">Long / tidy</option><option value="single">Simple time series</option><option value="static">Static categorical</option></select></Field> : <p className="hint">One time series per file</p>}{props.inputFormat !== "static" ? <Field label="Time column"><ColumnSelect ariaLabel="Time column" columns={columns} value={props.timeColumn} onChange={props.setTimeColumn} /></Field> : null}{props.source !== "csv-files" && ["long", "static"].includes(props.inputFormat) ? <Field label="Category column"><ColumnSelect ariaLabel="Category column" columns={columns} value={props.categoryColumn} onChange={props.setCategoryColumn} /></Field> : null}</div></div>
        <div className="import-field-group"><h3>Values and units</h3><fieldset className="value-columns"><legend>{props.source === "csv-files" || props.inputFormat !== "wide" ? "Value column" : "Value columns"}</legend>{numericColumns.length ? numericColumns.map((column) => <label key={column.id}><input name="import-value-column" type={props.source === "csv-files" || props.inputFormat !== "wide" ? "radio" : "checkbox"} checked={props.selectedValueColumns.has(column.name)} onChange={() => props.toggleValue(column.name)} /> <span>{column.name}</span></label>) : <p className="field-error">No usable numeric columns were detected. Check the data or parsing options.</p>}</fieldset><div className="form-grid"><Field label="Unit"><select aria-label="Unit" value={props.unit} onChange={(event) => props.setUnit(event.target.value as Unit)}><option value="">Choose a unit</option><option value="probability">Probability</option><option value="percent">Percent</option><option value="currency">Currency</option><option value="number">Number</option><option value="custom">Custom</option></select></Field>{props.unit === "currency" ? <Field label="Currency"><select aria-label="Currency" value={props.currencyUnspecified ? "unspecified" : props.currencyCode} onChange={(event) => { props.setCurrencyUnspecified(event.target.value === "unspecified"); if (event.target.value !== "unspecified") props.setCurrencyCode(event.target.value); }}>{currencyCodes.map((code) => <option key={code} value={code}>{code}</option>)}<option value="unspecified">Unspecified currency</option></select></Field> : null}{props.unit === "custom" ? <Field label="Unit label"><input aria-label="Unit label" value={props.customLabel} onChange={(event) => props.setCustomLabel(event.target.value)} placeholder="kg" /></Field> : null}</div></div>
      </fieldset>
      <div className="import-review-notice"><span>{confirmationRequired ? "Check the proposed choices before continuing." : "Suggested columns are selected. You can change them above."}</span>{!interpretationComplete ? <strong>Choose the required columns and unit to continue.</strong> : null}</div>
      <div className="import-preview-heading"><h3>{interpretationHeading(interpretation?.shape)}</h3><p className="interpretation-meta">{interpretation?.row_count ?? dataset?.rows?.length ?? 0} rows · {columns.length} columns{interpretation?.time?.frequency ? ` · ${capitalize(interpretation.time.frequency)}` : ""}</p></div>
      {review.datasets.length > 1 ? <div className="import-dataset-summary" aria-label="Imported files">{review.datasets.map((item, index) => <span key={item.dataset_id}>{item.title || `File ${index + 1}`} <small>{item.rows?.length ?? 0} rows</small></span>)}</div> : null}
      {interpretation?.time?.parsed_start && interpretation.time.parsed_end ? <p className="hint import-date-summary">{formatCompactDate(interpretation.time.parsed_start)} to {formatCompactDate(interpretation.time.parsed_end)}</p> : null}
      <ParsingOptions pending={props.pending} delimiter={props.delimiter} setDelimiter={props.setDelimiter} headerRow={props.headerRow} setHeaderRow={props.setHeaderRow} dateFormat={props.dateFormat} setDateFormat={props.setDateFormat} onReparse={props.onReparse} />
      <ShapeHelp />
    </section>

    <section className="review-section diagnostics"><p className={findings.length ? "hint" : "suggestion-note"}>{findings.length ? `${findings.length} parsing or data-quality item${findings.length === 1 ? "" : "s"} to review.` : "Data looks valid - no parsing problems found."}</p>{confirmationRequired || findings.some((item) => item.severity === "error" || item.severity === "warning") ? <div className="inline-warning import-validation-summary" role="status"><strong>Check before continuing</strong><FindingList items={[...review.ambiguous_interpretations, ...findings.filter((item) => item.severity === "error" || item.severity === "warning")]} empty="Confirm the data shape, columns and unit above." /></div> : null}<details><summary>Data preview and issues</summary><h2>Selected data sample</h2><PreviewTable dataset={dataset} columnNames={previewColumns} limit={5} formatted /><h2>Detected columns</h2><div className="column-list">{interpretation?.profiles?.map((profile) => <article key={profile.column_id}><strong>{profile.name}</strong><span>{capitalize(profile.primitive_type)}</span></article>)}</div><h2>Original data preview</h2><PreviewTable dataset={dataset} /><h2>Items to review</h2><FindingList items={findings} empty="Data looks valid - no issues found." /><h2>Other possible interpretations</h2><FindingList items={[...(interpretation?.alternatives ?? []), ...review.ambiguous_interpretations]} empty="No other interpretations were found." /><h2>Suggested fixes</h2><FindingList items={transformations} empty="No fixes were suggested." /></details></section>
    <div className="import-complete-actions"><Field label="Project title (optional)"><input disabled={props.pending} value={props.title} onChange={(event) => props.setTitle(event.target.value)} placeholder="Untitled dataset" /></Field><button className="primary-action" type="button" onClick={props.onCreate} disabled={props.pending || !interpretationComplete}>{props.pending ? "Saving project..." : "Continue to chart selection"}</button></div>
  </div>;
}

function ParsingOptions(props: {
  pending: boolean;
  delimiter: string;
  setDelimiter: (value: string) => void;
  headerRow: string;
  setHeaderRow: (value: string) => void;
  dateFormat: "" | "mdy" | "dmy";
  setDateFormat: (value: "" | "mdy" | "dmy") => void;
  onReparse?: () => void;
}) {
  return <details className="parser-overrides">
    <summary>Advanced file settings</summary>
    <p className="hint">Change these only if dates, headers or columns look wrong.</p>
    <fieldset disabled={props.pending} className="form-grid import-parser-fields">
      <Field label="Delimiter"><select aria-label="Delimiter" value={props.delimiter} onChange={(event) => props.setDelimiter(event.target.value)}><option value="">Automatic</option><option value=",">Comma</option><option value=";">Semicolon</option><option value="\t">Tab</option><option value="|">Pipe</option><option value="whitespace">Repeated whitespace</option></select></Field>
      <Field label="Header row" info="Use 0 for the first row, 1 for the second row, and so on. Leave blank to detect it automatically."><input type="number" min="0" placeholder="Automatic" value={props.headerRow} onChange={(event) => props.setHeaderRow(event.target.value)} /></Field>
      <Field label="Ambiguous date format" info="For a date like 03/04/2026, choose whether the month or day comes first."><select aria-label="Ambiguous date format" value={props.dateFormat} onChange={(event) => props.setDateFormat(event.target.value as "" | "mdy" | "dmy")}><option value="">Automatic</option><option value="mdy">Month / day / year</option><option value="dmy">Day / month / year</option></select></Field>
    </fieldset>
    {props.onReparse ? <button disabled={props.pending} className="secondary-action" type="button" onClick={props.onReparse}>Reparse with these options</button> : null}
  </details>;
}

function isNumericColumn(column: ImportReview["datasets"][number]["columns"][number]): boolean {
  return ["integer", "float", "decimal", "number"].includes(column.primitive_type);
}

function requiresInterpretationConfirmation(props: Parameters<typeof ReviewResults>[0]): boolean {
  if (props.source === "polymarket") return false;
  if (props.review.interpretations?.[0]?.requires_confirmation) return true;
  return !isInterpretationComplete(props);
}

function isInterpretationComplete(props: Parameters<typeof ReviewResults>[0]): boolean {
  if (!props.suggestionsApplied || !props.unit || !props.valueColumns.length) return false;
  if (props.unit === "custom" && !props.customLabel.trim()) return false;
  if (props.source === "csv-files") return Boolean(props.timeColumn && props.valueColumns.length === 1);
  if (props.inputFormat !== "static" && !props.timeColumn) return false;
  if (["single", "long", "static"].includes(props.inputFormat) && props.valueColumns.length !== 1) return false;
  return !["long", "static"].includes(props.inputFormat) || Boolean(props.categoryColumn);
}

function formatPreviewValue(value: unknown): string {
  if (value === null || value === undefined) return "Missing";
  if (typeof value === "number") return new Intl.NumberFormat(undefined, { maximumFractionDigits: 6 }).format(value);
  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}T/.test(value) && Number.isFinite(Date.parse(value))) return formatCompactDate(value);
  return String(value);
}

function interpretationHeading(shape: string | undefined): string {
  const labels: Record<string, string> = {
    simple_time_series: "We found a time series",
    wide_time_series: "We found a multi-series time series",
    long_time_series: "We found a categorized time series",
    static_categorical: "We found category data",
    ohlc_time_series: "We found historical market data",
    multi_metric_time_series: "We found several temporal metrics",
  };
  return labels[shape ?? ""] ?? "We found multiple possible interpretations";
}

function confidenceLabel(state: string | undefined): string {
  if (state === "high") return "High confidence";
  if (state === "needs_confirmation") return "Needs confirmation";
  return "Ambiguous";
}

function ShapeHelp() {
  const shapes = [
    ["Simple time series", "One date column and one value column, such as date and price."],
    ["Multi-series / wide", "One date column with several value columns, such as date, OpenAI, and Anthropic."],
    ["Long / tidy", "Each row contains a date, category, and value."],
    ["Static categorical", "Categories and values without a time column, such as country and population."],
    ["Time series with multiple value columns", "Several measurements share one date column; choose which measurements to chart."],
  ] as const;
  return <div className="shape-help" aria-label="Data shape help">{shapes.map(([label, content]) => <span key={label}>{label}<InfoTooltip label={`${label} help`} content={content} /></span>)}</div>;
}

function formatCompactDate(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" }).format(new Date(value));
}

function capitalize(value: string): string { return value.charAt(0).toUpperCase() + value.slice(1); }

function Field({ label, info, children }: { label: string; info?: string; children: React.ReactNode }) { const hints: Record<string, string> = { "Data shape": "Choose the layout that matches your table. Use the examples below if you are unsure.", "Unit": "Choose how values should be read and displayed: for example, 0.52 as a probability or 52 as a percent.", "Time column": "The column containing dates or timestamps.", "Category column": "The column containing names or groups." }; const content = info ?? hints[label]; return <div className="field-with-info"><label className="field"><span>{label}</span>{children}</label>{content ? <InfoTooltip label={`${label} help`} content={content} /> : null}</div>; }
function ColumnSelect({ ariaLabel, columns, value, onChange }: { ariaLabel: string; columns: ImportReview["datasets"][number]["columns"]; value: string; onChange: (value: string) => void }) { return <select aria-label={ariaLabel} value={value} onChange={(event) => onChange(event.target.value)}><option value="">Choose a column</option>{columns.map((column) => <option key={column.id} value={column.name}>{column.name}</option>)}</select>; }
function PreviewTable({dataset, columnNames, limit = 10, formatted = false}: {dataset: ImportReview["datasets"][number] | undefined; columnNames?: string[]; limit?: number; formatted?: boolean}) {
  if (!dataset) return null;
  const columns = (dataset.columns ?? []).filter((column) => !columnNames || columnNames.includes(column.name));
  if (!columns.length) return <p className="hint">Choose columns above to see a sample.</p>;
  return <div className="table-wrap" tabIndex={0} role="region" aria-label={formatted ? "Selected data preview" : "Original data preview"}><table><thead><tr>{columns.map((column) => <th key={column.id}>{column.name}</th>)}</tr></thead><tbody>{(dataset.rows ?? []).slice(0, limit).map((row) => <tr key={row.id}>{columns.map((column) => { const cell = row.values[column.id]; return <td key={column.id}>{formatted ? formatPreviewValue(cell?.state === "missing" ? null : cell?.value ?? cell?.raw) : cell?.raw}</td>; })}</tr>)}</tbody></table></div>;
}
function FindingList({ items, empty }: { items: Array<Record<string, unknown>>; empty: string }) { return items.length ? <ul className="finding-list">{items.map((item, index) => <li key={String(item.id ?? index)}><strong>{String(item.severity ?? item.status ?? "Review")}</strong> {String(item.message ?? item.explanation ?? item.description ?? item.reason ?? item.reasons ?? "")}</li>)}</ul> : <p className="hint">{empty}</p>; }
function messageFor(reason: unknown): string {
  if (reason instanceof TypeError) return "We couldn't connect. Check your connection and try again; your selections are still here.";
  if (reason instanceof ImportRequestError && reason.message.startsWith("CSV file is empty:")) return "This file is empty. Choose a file with column names and at least one data row.";
  if (reason instanceof ImportRequestError && reason.status >= 500) return "This source couldn't be loaded right now. Please try again in a moment.";
  return reason instanceof ImportRequestError || reason instanceof Error ? reason.message : "We couldn't finish this import. Check your data and try again.";
}
