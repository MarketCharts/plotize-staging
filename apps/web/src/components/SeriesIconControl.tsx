"use client";

import {useRef, useState} from "react";
import type {components} from "@/lib/api/schema";
import {designImageTypes, uploadDesignImage} from "./BackgroundImageControl";

type Icon = components["schemas"]["SeriesIcon"];
export function SeriesIconControl({projectId, label, value, disabled, onSave}: {
  projectId: string;
  label: string;
  value?: Icon | null;
  disabled: boolean;
  onSave: (value: Icon | null) => Promise<boolean>;
}) {
  const [draft, setDraft] = useState(value ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const uploading = useRef(false);
  async function upload(file: File) {
    if (uploading.current) return;
    uploading.current = true;
    setBusy(true);
    setError("");
    try {
      const asset = await uploadDesignImage(projectId, file);
      const next: Icon = {visible: true, size: 32, shape: "circle", gap: 6,
        border_color: "#ffffff", border_size: 0, position_x: .5, position_y: .5,
        ...draft, asset};
      setDraft(next);
      await onSave(next);
    } catch (reason) {
      setError(reason instanceof TypeError ? "Could not reach Plotize. Try again."
        : reason instanceof Error && reason.name === "TimeoutError" ? "The image upload timed out. Try again."
        : reason instanceof Error ? reason.message : "Image upload failed.");
    } finally {
      uploading.current = false;
      setBusy(false);
    }
  }
  return <details className="series-icon-editor">
    <summary>{value ? "Edit series icon" : "Add series icon"}</summary>
    <div className="gradient-control">
      <fieldset disabled={disabled || busy}>
        <label className="field"><span>Icon image</span>
          <input aria-label={`${label} icon image`} type="file" accept={designImageTypes}
            onChange={(event) => {
              const file = event.currentTarget.files?.[0];
              event.currentTarget.value = "";
              if (file) void upload(file);
            }} />
        </label>
        {draft ? <>
          <label className="toggle-field"><input type="checkbox" checked={draft.visible}
            onChange={(event) => setDraft({...draft, visible: event.target.checked})} /> Show icon</label>
          <div className="design-control-grid">
            <label className="field"><span>Icon shape</span><select value={draft.shape === "rounded" ? "circle" : draft.shape}
              onChange={(event) => setDraft({...draft, shape: event.target.value as Icon["shape"]})}>
              <option value="circle">Circle crop</option>
              <option value="original">Fit full image</option>
            </select></label>
            {([
              ["size", "Endpoint circle size", 12, 72, 1], ["gap", "Label spacing", 2, 20, 1],
              ["position_x", "Horizontal crop", 0, 1, .01], ["position_y", "Vertical crop", 0, 1, .01],
            ] as const).map(([key, name, min, max, step]) => <label className="field" key={key}>
              <span className="gradient-slider-heading">{name} <output>{step === 1 ? `${draft[key]} px` : `${Math.round(draft[key] * 100)}%`}</output></span>
              <input aria-label={name} type="range" min={min} max={max} step={step} value={draft[key]}
                onChange={(event) => setDraft({...draft, [key]: Number(event.target.value)})} />
            </label>)}
          </div>
          <div className="gradient-stops">
            {draft !== value ? <button type="button" className="secondary-action" onClick={() => void onSave(draft)}>Apply icon settings</button> : null}
            <button type="button" className="text-action" onClick={() => {
              if (value) void onSave(null);
              else setDraft(null);
            }}>Remove icon</button>
          </div>
        </> : null}
      </fieldset>
      {busy ? <p role="status">Uploading icon...</p> : null}
      {error ? <p role="alert" className="field-error">{error}</p> : null}
    </div>
  </details>;
}
