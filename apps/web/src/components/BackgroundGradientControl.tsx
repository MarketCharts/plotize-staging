"use client";

import {useState} from "react";
import type {components} from "@/lib/api/schema";

type Gradient = components["schemas"]["BackgroundGradient"];

const gradientDefaults = {angle: 90, center_x: 0.5, center_y: 0.5, spread: 1};
const colorStop = (position: number, color: string) => ({position, color, opacity: 1});
const presets: Record<string, Gradient> = {
  "Glass coast": {
    ...gradientDefaults, kind: "linear", angle: 135,
    stops: [colorStop(0, "#d7f2ed"), colorStop(1, "#f5f8fd")],
  },
  "Warm horizon": {
    ...gradientDefaults, kind: "linear", angle: 25,
    stops: [
      colorStop(0, "#fff4e2"), colorStop(0.62, "#fce5e1"),
      colorStop(1, "#f7f2ff"),
    ],
  },
  "Spotlight": {
    ...gradientDefaults, kind: "radial", center_y: 0.38, spread: 0.9,
    stops: [colorStop(0, "#ffffff"), colorStop(1, "#c7d6e6")],
  },
};

export function BackgroundGradientControl({value, base, disabled, onSave}: {
  value?: Gradient | null;
  base: string;
  disabled: boolean;
  onSave: (value: Gradient | null) => void;
}) {
  const [draft, setDraft] = useState<Gradient | null>(value ?? null);
  const [selected, setSelected] = useState(0);
  const stop = draft?.stops[selected];
  const min = selected > 0 ? Math.round(draft!.stops[selected - 1].position * 1000) + 1 : 0;
  const max = draft && selected < draft.stops.length - 1
    ? Math.round(draft.stops[selected + 1].position * 1000) - 1 : 1000;
  const cssStops = draft?.stops.map(({color, position, opacity}) =>
    `${color}${Math.round((opacity ?? 1) * 255).toString(16).padStart(2, "0")} ${position * 100}%`).join(", ");

  function updateStop(update: Partial<Gradient["stops"][number]>) {
    if (!draft) return;
    setDraft({...draft, stops: draft.stops.map((item, index) => index === selected ? {...item, ...update} : item)});
  }

  function addStop() {
    if (!draft || !stop) return;
    const bounds = [0, ...draft.stops.map((item) => item.position), 1];
    const gaps = bounds.slice(1).map((end, index) => ({end, start: bounds[index]}));
    const gap = gaps.reduce((a, b) => b.end - b.start > a.end - a.start ? b : a);
    const position = (gap.start + gap.end) / 2;
    const next = [...draft.stops, {...stop, position}].sort((a, b) => a.position - b.position);
    setDraft({...draft, stops: next});
    setSelected(next.findIndex((item) => item.position === position));
  }

  return <div className="gradient-control">
    <fieldset disabled={disabled}>
      <div className="design-control-grid">
        <label className="field"><span>Background style</span>
          <select value={draft?.kind ?? "solid"} onChange={(event) => {
            const kind = event.target.value;
            setDraft(kind === "solid" ? null : {...(draft ?? presets["Glass coast"]), kind: kind as Gradient["kind"]});
            setSelected(0);
          }}><option value="solid">Solid</option><option value="linear">Linear gradient</option>
            <option value="radial">Radial gradient</option></select>
        </label>
        <label className="field"><span>Gradient presets</span>
          <select value="" onChange={(event) => {
            if (!presets[event.target.value]) return;
            setDraft(presets[event.target.value]); setSelected(0);
          }}>
            <option value="">Choose a preset</option>
            {Object.keys(presets).map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>
      </div>
      {draft && stop ? <>
        <div className="gradient-swatch" aria-hidden="true" style={{
          backgroundColor: base,
          backgroundImage: draft.kind === "linear" ? `linear-gradient(${draft.angle ?? 90}deg, ${cssStops})`
            : `radial-gradient(circle at ${draft.center_x * 100}% ${draft.center_y * 100}%, ${draft.stops.map(({color, position, opacity}) =>
                `${color}${Math.round(opacity * 255).toString(16).padStart(2, "0")} ${position * draft.spread * 100}%`).join(", ")})`,
        }} />
        <div className="gradient-stops" aria-label="Gradient stops">
          {draft.stops.map((item, index) => <button key={index} type="button" className="secondary-action"
            aria-pressed={index === selected} onClick={() => setSelected(index)}>
            <span className="gradient-stop-swatch" style={{background: item.color}} />
            {Math.round(item.position * 100)}%
          </button>)}
          <button type="button" className="secondary-action" disabled={draft.stops.length >= 8} onClick={addStop}>Add stop</button>
          <button type="button" className="text-action" disabled={draft.stops.length <= 2} onClick={() => {
            setDraft({...draft, stops: draft.stops.filter((_, index) => index !== selected)});
            setSelected(Math.max(0, selected - 1));
          }}>Remove stop</button>
        </div>
        <div className="design-control-grid">
          <label className="field"><span>Stop color</span><input type="color" value={stop.color}
            onChange={(event) => updateStop({color: event.target.value})} /></label>
          <Slider label="Position" value={Math.round(stop.position * 1000)} min={min} max={Math.max(min, max)} display={`${Math.round(stop.position * 100)}%`}
            change={(n) => updateStop({position: n / 1000})} />
          <Slider label="Opacity" value={Math.round((stop.opacity ?? 1) * 100)} display={`${Math.round((stop.opacity ?? 1) * 100)}%`}
            change={(n) => updateStop({opacity: n / 100})} />
          {draft.kind === "linear"
            ? <Slider label="Angle" value={draft.angle ?? 90} max={360} display={`${draft.angle ?? 90}°`}
              change={(n) => setDraft({...draft, angle: n})} />
            : <>
              <Slider label="Center X" value={(draft.center_x ?? 0.5) * 100} change={(n) => setDraft({...draft, center_x: n / 100})} />
              <Slider label="Center Y" value={(draft.center_y ?? 0.5) * 100} change={(n) => setDraft({...draft, center_y: n / 100})} />
              <Slider label="Spread" value={(draft.spread ?? 1) * 100} min={10} max={200} change={(n) => setDraft({...draft, spread: n / 100})} />
            </>}
        </div>
      </> : null}
      {draft !== (value ?? null) ? <button type="button" className="secondary-action" onClick={() => onSave(draft)}>Apply background style</button> : null}
    </fieldset>
  </div>;
}

function Slider({label, value, display, min = 0, max = 100, change}: {
  label: string; value: number; display?: string; min?: number; max?: number; change: (n: number) => void;
}) {
  return <label className="field">
    <span className="gradient-slider-heading">{label} <output>{display ?? `${Math.round(value)}%`}</output></span>
    <input aria-label={label} type="range" min={min} max={max} value={value}
      onChange={(event) => change(Number(event.target.value))} />
  </label>;
}
