"use client";

import type {MovementList, ProjectRead} from "@/lib/api/projects";
import type {ReactNode} from "react";

type Movement = MovementList["movements"][number];
type Presentation = NonNullable<MovementList["presentations"]>[number];
type Series = NonNullable<ProjectRead["project"]["selected_series"]>[number];

export function MovementMiniPreview({
  chartType,
  color,
  movement,
  presentation,
  series,
}: {
  chartType: string;
  color: string;
  movement: Movement;
  presentation: Presentation;
  series: Series | undefined;
}) {
  if (chartType === "line") {
    return <LinePreview color={color} movement={movement} series={series} />;
  }
  if (chartType === "pie" || chartType === "donut") {
    return <SharePreview chartType={chartType} color={color} presentation={presentation} />;
  }
  return <BarPreview color={color} movement={movement} presentation={presentation} />;
}

function LinePreview({color, movement, series}: {color: string; movement: Movement; series: Series | undefined}) {
  const points = series?.points ?? [];
  if (points.length < 2) return <PreviewEmpty />;
  const start = Date.parse(movement.start_timestamp);
  const end = Date.parse(movement.end_timestamp);
  const startIndex = Math.max(0, points.findIndex((point) => Date.parse(point.timestamp) >= start) - 2);
  const rawEndIndex = points.findIndex((point) => Date.parse(point.timestamp) > end);
  const endIndex = Math.min(points.length, (rawEndIndex < 0 ? points.length : rawEndIndex) + 2);
  const context = points.slice(startIndex, endIndex);
  const times = context.map((point) => Date.parse(point.timestamp));
  const values = context.map((point) => point.value);
  const minimumTime = Math.min(...times);
  const maximumTime = Math.max(...times);
  const minimumValue = Math.min(...values);
  const maximumValue = Math.max(...values);
  const x = (value: number) => 14 + ((value - minimumTime) / Math.max(1, maximumTime - minimumTime)) * 292;
  const y = (value: number) => 94 - ((value - minimumValue) / Math.max(1e-9, maximumValue - minimumValue)) * 72;
  const path = context.map((point, index) => `${index === 0 ? "M" : "L"} ${x(Date.parse(point.timestamp))} ${y(point.value)}`).join(" ");
  const highlightX = x(Math.max(minimumTime, start));
  const highlightEnd = x(Math.min(maximumTime, end));
  return <svg aria-label="Line movement preview" className="movement-mini-svg" role="img" viewBox="0 0 320 112">
    <rect fill="currentColor" opacity="0.09" width={Math.max(6, highlightEnd - highlightX)} x={highlightX} y="12" height="88" />
    <path d={path} fill="none" stroke={color} strokeLinecap="round" strokeLinejoin="round" strokeWidth="5" />
  </svg>;
}

function BarPreview({color, movement, presentation}: {color: string; movement: Movement; presentation: Presentation}) {
  const maximum = Math.max(Math.abs(movement.start_value), Math.abs(movement.end_value), 1e-9);
  const beforeWidth = Math.max(3, Math.abs(movement.start_value) / maximum * 112);
  const afterWidth = Math.max(3, Math.abs(movement.end_value) / maximum * 112);
  return <div aria-label="Bar movement preview" className="before-after-preview">
    <PreviewState label="Before" value={presentation.start_value_label}><span className="mini-bar" style={{backgroundColor: color, width: `${beforeWidth}px`}} /></PreviewState>
    <span aria-hidden="true" className="preview-arrow">→</span>
    <PreviewState label="After" value={presentation.end_value_label}><span className="mini-bar" style={{backgroundColor: color, width: `${afterWidth}px`}} /></PreviewState>
  </div>;
}

function SharePreview({chartType, color, presentation}: {chartType: string; color: string; presentation: Presentation}) {
  const before = presentation.start_share ?? 0;
  const after = presentation.end_share ?? 0;
  return <div aria-label={`${chartType} share movement preview`} className="before-after-preview share-preview">
    <ShareState color={color} label="Before" share={before} />
    <span aria-hidden="true" className="preview-arrow">→</span>
    <ShareState color={color} label="After" share={after} />
  </div>;
}

function ShareState({color, label, share}: {color: string; label: string; share: number}) {
  const circumference = 2 * Math.PI * 25;
  return <div className="preview-state"><span>{label}</span><svg viewBox="0 0 64 64"><circle cx="32" cy="32" fill="none" r="25" stroke="currentColor" strokeOpacity="0.12" strokeWidth="10" /><circle cx="32" cy="32" fill="none" r="25" stroke={color} strokeDasharray={`${share * circumference} ${circumference}`} strokeLinecap="round" strokeWidth="10" transform="rotate(-90 32 32)" /></svg><strong>{Math.round(share * 1000) / 10}%</strong></div>;
}

function PreviewState({children, label, value}: {children: ReactNode; label: string; value: string}) {
  return <div className="preview-state"><span>{label}</span><div className="mini-bar-track">{children}</div><strong>{value}</strong></div>;
}

function PreviewEmpty() {
  return <div className="preview-empty">Preview unavailable</div>;
}
