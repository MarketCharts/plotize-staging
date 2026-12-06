"use client";

import Link from "next/link";
import {usePathname} from "next/navigation";
import {useEffect, useState, type ReactNode} from "react";

import type {ProjectRead} from "@/lib/api/projects";

type Step = {
  label: string;
  detail: string;
  href: string;
  complete: boolean;
};

export function WorkflowStepper({projectId, project, revision, children}: {
  projectId: string;
  project: ProjectRead["project"];
  revision: number;
  children: ReactNode;
}) {
  const pathname = usePathname();
  const [hash, setHash] = useState("");
  useEffect(() => {
    const updateHash = () => setHash(window.location.hash);
    updateHash();
    window.addEventListener("hashchange", updateHash);
    window.addEventListener("popstate", updateHash);
    return () => {
      window.removeEventListener("hashchange", updateHash);
      window.removeEventListener("popstate", updateHash);
    };
  }, [pathname]);
  const base = `/projects/${projectId}`;
  const hasHighlights = Boolean(
    project.highlights?.some((item) => item.enabled)
    || project.custom_highlights?.some((item) => item.enabled)
    || project.research_highlights?.some((item) => item.selected && item.enabled),
  );
  const steps: Step[] = [
    {label: "Import", detail: "Data and interpretation", href: "/import", complete: true},
    {label: "Chart", detail: "Chart type and series", href: `${base}/chart`, complete: Boolean(project.chart_spec)},
    {label: "Highlights & Titles", detail: "Story moments and wording", href: `${base}/highlights`, complete: hasHighlights},
    {label: "Design", detail: "Preview and appearance", href: `${base}/design`, complete: false},
    {label: "Export", detail: "PNG, HTML, or MP4", href: `${base}/design#export`, complete: false},
  ];

  return <div className="workflow-shell">
    <aside className="workflow-stepper">
      <Link className="workflow-back-link" href="/projects">All projects</Link>
      <div className="workflow-project">
        <span>Current project</span>
        <strong>{project.title}</strong>
        <small>Revision {revision} saved</small>
      </div>
      <nav aria-label="Project workflow">
        <div className="workflow-stepper-heading">
          <span>Workflow</span>
          <span>{steps.length} steps</span>
        </div>
        <ol>
          {steps.map((step, index) => {
            const [stepPath, fragment] = step.href.split("#");
            const current = pathname === stepPath && (fragment ? hash === `#${fragment}` : hash !== "#export");
            return <li key={step.label} className={current ? "current" : step.complete ? "complete" : ""}>
              <Link href={step.href} onClick={() => setHash(fragment ? `#${fragment}` : "")} aria-current={current ? "step" : undefined}>
                <span className="workflow-step-number">{step.complete ? "Done" : index + 1}</span>
                <span><strong>{step.label}</strong><small>{step.detail}</small></span>
              </Link>
            </li>;
          })}
        </ol>
      </nav>
    </aside>
    <div className="workflow-content">{children}</div>
  </div>;
}
