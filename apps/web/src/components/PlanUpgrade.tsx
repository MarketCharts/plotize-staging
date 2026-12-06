"use client";

import Link from "next/link";
import {useEffect, useState} from "react";
import {apiClient} from "@/lib/api/client";
import type {components} from "@/lib/api/schema";
import {marketingCopy} from "@/lib/marketing";

type Catalog = components["schemas"]["PublicPlanCatalog"];
export type UpgradeNeed = {kind: "video"; shortEdge: number; longEdge: number; seconds: number; fps: number}
  | {kind: "watermark"} | {kind: "allowance"; key: "mp4" | "png" | "html" | "ai_research" | "projects"; currentLimit: number};

const labels = {mp4: "MP4 exports per month", png: "PNG renders per month", html: "HTML exports per month",
  ai_research: "AI Research requests per month", projects: "saved projects"};

export function PlanUpgrade({needs}: {needs: UpgradeNeed[]}) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void apiClient.GET("/v1/public/plans", {signal: AbortSignal.any([controller.signal, AbortSignal.timeout(3000)])})
      .then(({data}) => {if (!controller.signal.aborted && data) setCatalog(data);})
      .catch(() => { /* An unknown offer must not become an upgrade promise. */ });
    return () => controller.abort();
  }, []);
  const pro = catalog?.plans?.pro;
  if (!pro || !catalog?.checkout_enabled) return null;
  const benefits = needs.flatMap(need => {
    if (need.kind === "watermark") return pro.watermark ? [] : ["watermark-free MP4s"];
    if (need.kind === "allowance") return pro[need.key] > need.currentLimit ? [`${pro[need.key]} ${labels[need.key]}`] : [];
    const supports = pro.short_edge >= need.shortEdge && pro.long_edge >= need.longEdge && pro.duration >= need.seconds && pro.fps >= need.fps;
    return supports ? [`up to ${pro.short_edge}p, ${pro.duration} seconds, and ${pro.fps} FPS`] : [];
  });
  const watermarkOnly = benefits.length === 1 && benefits[0] === "watermark-free MP4s";
  return benefits.length ? <p className="contextual-upgrade"><span>{watermarkOnly
    ? "Export your video without the Plotize watermark."
    : `Pro includes ${benefits.join("; ")}.`}</span>{" "}
    <Link href="/account" prefetch={false} data-funnel-event="upgrade_clicked">{marketingCopy.upgradeAction}</Link></p> : null;
}
