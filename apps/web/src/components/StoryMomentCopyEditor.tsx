"use client";

import {useRef, useState} from "react";

import {InfoTooltip} from "@/components/InfoTooltip";
import {LoadingStatus} from "@/components/LoadingStatus";
import {useDebouncedTextUpdates} from "@/lib/useDebouncedTextUpdates";

type CopySource = "default" | "ai" | "manual" | "research";

type ActiveCopy = {
  text: string;
  source: CopySource;
  based_on?: "default" | "ai" | "research" | null;
};

type CopyOption = {
  id: string;
  text: string;
  source: "default" | "ai" | "research";
  style: string;
};

export function StoryMomentCopyEditor({
  activeCopy,
  activityLabel,
  draftKey,
  aiOptions,
  defaultOptions = [],
  disabled,
  expanded,
  kind,
  aiLocked = false,
  onExpandedChange,
  onGenerate,
  onSave,
  onSelect,
}: {
  activeCopy?: ActiveCopy | null;
  activityLabel?: string;
  draftKey: string;
  aiOptions: CopyOption[];
  defaultOptions?: CopyOption[];
  disabled: boolean;
  expanded: boolean;
  kind: "movement" | "research";
  aiLocked?: boolean;
  onExpandedChange: (expanded: boolean) => void;
  onGenerate: () => Promise<boolean>;
  onSave: (text: string) => Promise<boolean>;
  onSelect: (optionId: string) => Promise<void>;
}) {
  const textUpdates = useDebouncedTextUpdates(`highlight:${draftKey}`, async (updates) => {
    if (!updates.title?.trim()) return false;
    setSaving(true);
    try { return await onSave(updates.title); }
    finally { setSaving(false); }
  });
  const draft = textUpdates.drafts.title ?? activeCopy?.text ?? "";
  const [aiError, setAiError] = useState(false);
  const [generating, setGenerating] = useState(false);
  const generatingRef = useRef(false);
  const [saving, setSaving] = useState(false);

  const saveTitle = async (closeAfterSave: boolean) => {
    if (!draft.trim()) return;
    if (!await textUpdates.flush()) return;
    if (closeAfterSave) onExpandedChange(false);
  };

  return <section className={`story-copy-editor${expanded ? " expanded" : ""}`}>
    <button
      aria-expanded={expanded}
      className="story-copy-summary"
      onClick={() => expanded ? void saveTitle(true) : onExpandedChange(true)}
      type="button"
    >
      <span><strong>Highlight title</strong><small>{activeCopy ? sourceLabel(activeCopy.source) : "Not set"}</small></span>
      <q>{activeCopy?.text ?? "Choose a title for this highlight."}</q>
      <span>{expanded ? "Done" : "Edit title"}</span>
    </button>
    {expanded ? <div className="story-copy-body">
      <div className="manual-copy-editor">
        <div className="field-with-info"><label className="field"><span>Current title</span><textarea aria-label="Current title" maxLength={500} rows={3} value={draft} onChange={(event) => textUpdates.update("title", event.target.value)} onBlur={(event) => { if (!(event.relatedTarget as Element | null)?.closest(".copy-editor-actions")) void textUpdates.flush(); }} /></label><InfoTooltip label="Manual title editing help" content="Edit the title directly when you want your own wording. This becomes the title shown for the highlight." /></div>
        <div className="copy-editor-footer"><span className={draft.length > 240 ? "copy-length-warning" : "hint"}>{draft.length}/500 characters{draft.length > 240 ? " - long titles may wrap across several lines" : ""}</span><div className="copy-editor-actions"><span className="title-save-status" role="status">{saving ? "Saving title..." : draft === activeCopy?.text ? "Saved" : "Unsaved changes"}</span><button className="secondary-action" disabled={disabled || saving || !draft.trim() || draft === activeCopy?.text} onClick={() => void saveTitle(false)} type="button">Save title</button><button className="primary-action" disabled={disabled || saving || !draft.trim()} onClick={() => void saveTitle(true)} type="button">{saving ? "Saving..." : "Done"}</button></div></div>
      </div>
      {kind === "movement" && defaultOptions.length ? <div className="copy-option-group">
        <div><strong>Default title suggestions <InfoTooltip label="Default title suggestions help" content="Ready-to-use titles based on this movement's values and dates." /></strong><small>Choose one, or write your own</small></div>
        <div className="copy-option-list" role="radiogroup" aria-label="Default title suggestions">
          {defaultOptions.map((option) => <button
            aria-checked={activeCopy?.source === "default" && activeCopy.text === option.text}
            className={activeCopy?.source === "default" && activeCopy.text === option.text ? "selected" : ""}
            disabled={disabled}
            key={option.id}
            onClick={() => void textUpdates.flush().then((saved) => { if (saved) void onSelect(option.id); })}
            role="radio"
            type="button"
          ><span aria-hidden="true" className="copy-radio" /><span>{option.text}</span></button>)}
        </div>
      </div> : null}

      {kind === "movement" && defaultOptions.length ? <div className="title-choice-divider"><span>OR</span></div> : null}

      {aiLocked ? null : <div className="create-ai-row"><button className="secondary-action create-ai-copy" disabled={disabled || saving || generating} onClick={() => void (async () => {
        if (generatingRef.current) return;
        generatingRef.current = true; setGenerating(true); setAiError(false);
        try { if (!await textUpdates.flush()) return; if (!await onGenerate()) setAiError(true); }
        catch { setAiError(true); }
        finally { generatingRef.current = false; setGenerating(false); }
      })()} type="button">
        {generating || activityLabel?.startsWith("Generating") ? "Generating titles..." : aiError ? "Retry AI titles" : aiOptions.length ? "Generate more AI titles" : "Create with AI"}
      </button><InfoTooltip label="Create with AI help" content="Generate alternative wording for the same selected highlight. Review the suggestions and choose the one you prefer." /></div>}
      {disabled && activityLabel ? <LoadingStatus label={activityLabel} compact /> : null}
      {aiError ? <p className="inline-error copy-ai-error" role="alert">AI titles were not created. Your current title is unchanged.</p> : null}

      {aiOptions.length ? <div className="copy-option-group ai-copy-options">
        <div><strong>AI title suggestions</strong><small>Grounded in this selected moment</small></div>
        <div className="copy-option-list" role="radiogroup" aria-label="AI title suggestions">
          {aiOptions.map((option) => <button
            aria-checked={activeCopy?.source === "ai" && activeCopy.text === option.text}
            className={activeCopy?.source === "ai" && activeCopy.text === option.text ? "selected" : ""}
            disabled={disabled}
            key={option.id}
            onClick={() => void textUpdates.flush().then((saved) => { if (saved) void onSelect(option.id); })}
            role="radio"
            type="button"
          ><span aria-hidden="true" className="copy-radio" /><span><small>{option.style}</small>{option.text}</span></button>)}
        </div>
      </div> : null}

    </div> : null}
  </section>;
}

function sourceLabel(source: CopySource): string {
  return source === "default" ? "Default" : source === "ai" ? "AI" : source === "research" ? "Research" : "Edited";
}
