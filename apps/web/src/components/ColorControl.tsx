"use client";

import {useEffect, useState} from "react";
import {usePathname} from "next/navigation";
import {useDebouncedTextUpdates} from "@/lib/useDebouncedTextUpdates";

type ColorControlProps = {
  disabled?: boolean;
  label: string;
  onCommit: (value: string) => void | Promise<boolean>;
  showLabel?: boolean;
  value: string;
};

function normalizeHex(value: string): string | null {
  const trimmed = value.trim();
  const short = /^#([0-9a-f]{3})$/i.exec(trimmed);
  if (short) return `#${short[1].split("").map((character) => character.repeat(2)).join("")}`.toUpperCase();
  return /^#[0-9a-f]{6}$/i.test(trimmed) ? trimmed.toUpperCase() : null;
}

export function ColorControl({disabled = false, label, onCommit, showLabel = true, value}: ColorControlProps) {
  const [draft, setDraft] = useState(value.toUpperCase());
  const pathname = usePathname();
  const textUpdates = useDebouncedTextUpdates(`color:${pathname}:${label}`, async (updates) => {
    const valid = normalizeHex(updates.color ?? "");
    if (valid === null) return false;
    if (valid === normalizeHex(value)) return true;
    return (await onCommit(valid)) !== false;
  });
  const displayedDraft = textUpdates.drafts.color ?? draft;
  const normalized = normalizeHex(displayedDraft);

  useEffect(() => setDraft(value.toUpperCase()), [value]);

  function schedule(next: string) {
    setDraft(next);
    textUpdates.update("color", next);
  }

  function flush() {
    const valid = normalizeHex(displayedDraft);
    if (valid !== null) void textUpdates.flush();
  }

  return <label className={showLabel ? "field color-control" : "color-control color-control-compact"}>
    {showLabel ? <span>{label}</span> : <span className="sr-only">{label}</span>}
    <span className="color-control-row">
      <input aria-label={`${label} picker`} disabled={disabled} type="color" value={normalized ?? value} onChange={(event) => schedule(event.target.value)} />
      <span aria-hidden="true" className="color-swatch" style={{backgroundColor: normalized ?? value}} />
      <input aria-invalid={normalized === null} aria-label={`${label} hex value`} disabled={disabled} maxLength={7} value={textUpdates.drafts.color ?? draft} onBlur={flush} onChange={(event) => { setDraft(event.target.value); textUpdates.update("color", event.target.value); }} onKeyDown={(event) => { if (event.key === "Enter") flush(); }} />
    </span>
    {normalized === null ? <small className="field-error">Use a hex color such as #075B63.</small> : null}
  </label>;
}
