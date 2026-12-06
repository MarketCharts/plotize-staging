"use client";

import {useRef, useState} from "react";
import {apiBaseUrl} from "@/lib/api/config";
import type {components} from "@/lib/api/schema";

type ImageStyle = components["schemas"]["BackgroundImage"];

const uploadLimit = 5 * 1024 * 1024;
export const designImageTypes = "image/png,image/jpeg,image/webp,image/gif";

async function resizeDesignImage(file: File): Promise<Blob> {
  if (file.size > 50 * 1024 * 1024) throw new Error("Choose an image up to 50 MB.");
  const header = new Uint8Array(await file.slice(0, 12).arrayBuffer());
  const signature = String.fromCharCode(...header);
  const type = header[0] === 137 && signature.slice(1, 4) === "PNG" ? "image/png"
    : header[0] === 255 && header[1] === 216 ? "image/jpeg"
    : signature.startsWith("RIFF") && signature.slice(8) === "WEBP" ? "image/webp"
    : /^GIF8[79]a/.test(signature) ? "image/gif" : null;
  if (!type) throw new Error("Choose a PNG, JPEG, WebP or GIF image.");
  try {
    const bitmap = await createImageBitmap(new Blob([file], {type}));
    try {
      const scale = Math.min(1, 1024 / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new Error("No canvas context");
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      const result = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, "image/png"));
      if (result && result.size <= uploadLimit) return result;
    } finally {
      bitmap.close();
    }
  } catch {
    // Some browsers cannot decode very large bitmaps even for local resizing.
  }
  throw new Error("This image could not be resized. Try a smaller PNG, JPEG, WebP or GIF.");
}

export async function uploadDesignImage(projectId: string, file: File): Promise<components["schemas"]["DesignImageRef"]> {
  async function submit(image: Blob) {
    const form = new FormData();
    form.append("file", image, image === file ? file.name : "image.png");
    const response = await fetch(`${apiBaseUrl()}/v1/projects/${encodeURIComponent(projectId)}/design-images`, {
      method: "POST", body: form, signal: AbortSignal.timeout(60_000),
    });
    return {response, result: await response.json().catch(() => null)};
  }

  const prepared = file.size > uploadLimit ? await resizeDesignImage(file) : file;
  let {response, result} = await submit(prepared);
  if (prepared === file && (response.status === 413 || (
    response.status === 422 && result?.code === "design_image_dimensions"
  ))) {
    ({response, result} = await submit(await resizeDesignImage(file)));
  }
  if (!response.ok) throw new Error(typeof result?.detail === "string" ? result.detail : "Image upload failed.");
  return result;
}

export function BackgroundImageControl({projectId, value, disabled, onSave}: {
  projectId: string;
  value?: ImageStyle | null;
  disabled: boolean;
  onSave: (value: ImageStyle | null) => Promise<boolean>;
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
      const result = await uploadDesignImage(projectId, file);
      const next: ImageStyle = {
        fit: "cover", position_x: 0.5, position_y: 0.5, scale: 1, opacity: 1, blur: 0,
        overlay: "dark", overlay_opacity: 0, ...draft, asset: result,
      };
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
  return <div className="gradient-control">
    <fieldset disabled={disabled || busy}>
      <label className="field"><span>Background image</span>
        <input type="file" accept={designImageTypes} onChange={(event) => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (file) void upload(file);
        }} />
      </label>
      {draft ? <>
        <div className="design-control-grid">
          <label className="field"><span>Image fit</span><select value={draft.fit}
            onChange={(event) => setDraft({...draft, fit: event.target.value as ImageStyle["fit"]})}>
            <option value="cover">Cover</option><option value="contain">Contain</option><option value="stretch">Stretch</option>
          </select></label>
          <label className="field"><span>Image overlay</span><select value={draft.overlay}
            onChange={(event) => setDraft({...draft, overlay: event.target.value as ImageStyle["overlay"]})}>
            <option value="dark">Dark</option><option value="light">Light</option>
          </select></label>
          {([
            ["position_x", "Horizontal position", 0, 1, .01], ["position_y", "Vertical position", 0, 1, .01],
            ["scale", "Image scale", .5, 3, .01], ["opacity", "Image opacity", 0, 1, .01],
            ["blur", "Image blur", 0, 30, 1], ["overlay_opacity", "Overlay opacity", 0, 1, .01],
          ] as const).map(([key, label, min, max, step]) => <label className="field" key={key}>
            <span className="gradient-slider-heading">{label}
              <output>{key === "blur" ? `${draft[key]} px` : `${Math.round(draft[key] * 100)}%`}</output>
            </span>
            <input aria-label={label} type="range" min={min} max={max} step={step} value={draft[key]}
              onChange={(event) => setDraft({...draft, [key]: Number(event.target.value)})} />
          </label>)}
        </div>
        <div className="gradient-stops">
          {draft !== value ? <button className="secondary-action" type="button" onClick={() => void onSave(draft)}>Apply image settings</button> : null}
          <button className="text-action" type="button" onClick={() => {
            if (!value) setDraft(null);
            else void onSave(null);
          }}>Remove background image</button>
        </div>
      </> : null}
    </fieldset>
    {busy ? <p role="status">Uploading image…</p> : null}
    {error ? <p role="alert" className="field-error">{error}</p> : null}
  </div>;
}
