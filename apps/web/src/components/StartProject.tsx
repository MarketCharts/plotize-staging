"use client";

import Link from "next/link";
import {useRouter} from "next/navigation";
import {useEffect, useRef, useState} from "react";
import {createTemplateProject, ImportRequestError} from "@/lib/api/imports";
import {demoStyles, publicTemplates, readDemoDraft, templateHref, type DemoDraft, type TemplateId} from "@/lib/public-templates";

export function StartProject({template, intent}: {template: TemplateId; intent?: string}) {
  const [restored, setRestored] = useState<{draft: DemoDraft | null} | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const saving = useRef(false);
  const id = useRef(intent);
  const router = useRouter();
  const example = publicTemplates[template];
  useEffect(() => {setRestored({draft: intent ? readDemoDraft(intent, template) : null});}, [intent, template]);

  async function save() {
    if (saving.current || !restored) return;
    saving.current = true;
    setBusy(true);
    setError("");
    try {
      const key = id.current ??= crypto.randomUUID();
      window.history.replaceState(window.history.state, "", templateHref(template, key));
      const {title, style = "original", accent = "original", highlights = true} = restored.draft ?? {};
      const result = await createTemplateProject({template, title, style, accent, highlights, intent: key});
      router.replace(`/projects/${encodeURIComponent(result.project_id)}/design`);
    } catch (problem) {
      setError(problem instanceof ImportRequestError ? problem.message : "Could not save your project. Please try again.");
      saving.current = false;
      setBusy(false);
    }
  }

  return <article className="start-template" aria-labelledby="start-template-title">
    <img src={example.poster} width={480} height={854} alt="" />
    <div><p className="eyebrow">Recommended for your first video</p>
      <h2 id="start-template-title">{restored?.draft?.title.trim() || example.title}</h2>
      <p>{example.description}</p>
      {restored?.draft && <p>Your demo choices are ready to take into the editor: {demoStyles[restored.draft.style]} style, highlights {restored.draft.highlights ? "on" : "off"}.</p>}
      {intent && restored && !restored.draft && <p role="status">Demo edits stay in the browser you used. You can start with this sample's original settings or <Link href="/#demo">return to the demo</Link>.</p>}
      <p>Save a copy, then use <strong>Design &amp; export</strong> to preview and export your first MP4.</p>
      {error && <p role="alert" className="error-message">{error}</p>}
      <button type="button" className="primary-action" onClick={save} disabled={!restored || busy}>{busy ? "Saving project..." : "Create sample project"}</button>
    </div>
  </article>;
}
