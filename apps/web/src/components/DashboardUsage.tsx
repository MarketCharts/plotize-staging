"use client";

import Link from "next/link";
import {useAccountUsage} from "@/lib/api/usage";
import {PlanUpgrade} from "./PlanUpgrade";

export function DashboardUsage() {
  const {usage, loading} = useAccountUsage();
  return <section className="commercial-section" aria-labelledby="allowances">
    <div className="commercial-header"><h2 id="allowances">Plan and usage</h2>
      <Link href="/account" className="text-link">Account details</Link>
    </div>
    {!usage ? <p role="status">{loading ? "Loading plan and usage..." : "Usage is unavailable. Try reloading the page."}</p> : <>
      <dl className="dashboard-usage">
        <div><dt>Current plan</dt><dd>{usage.plan === "pro" ? "Pro" : "Free"}</dd></div>
        {([["mp4", "MP4 exports left"], ["ai_title", "AI titles left"], ["ai_research", "Research requests left"]] as const).map(
          ([key, label]) => usage.usage[key] && <div key={key}><dt>{label}</dt><dd>{usage.usage[key].remaining}</dd></div>,
        )}
      </dl>
      <p>Allowances reset <time dateTime={usage.reset_at}>{new Date(usage.reset_at).toLocaleDateString(undefined, {dateStyle: "medium"})}</time>.</p>
      {usage.usage.projects?.remaining === 0 && <><p>Your project slots are full. Delete an unused project to make room.</p>
        {usage.plan === "free" && !usage.suspended && <PlanUpgrade needs={[{kind: "allowance", key: "projects", currentLimit: usage.usage.projects.limit}]} />}</>}
    </>}
  </section>;
}
