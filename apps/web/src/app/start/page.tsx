import Link from "next/link";
import {StartProject} from "@/components/StartProject";
import {isDemoIntent, isTemplateId} from "@/lib/public-templates";

export const metadata = {title: "Start a video | Plotize", robots: {index: false, follow: false}};

export default async function StartPage({searchParams}: {searchParams: Promise<{template?: string; intent?: string}>}) {
  const query = await searchParams;
  const template = isTemplateId(query.template) ? query.template : "wind";
  const intent = isTemplateId(query.template) && isDemoIntent(query.intent) ? query.intent : undefined;
  return <section className="page-shell commercial-workspace start-workspace">
    <p className="eyebrow">New project</p>
    <h1>Start a video</h1>
    {query.template && !isTemplateId(query.template) && <p role="status">That sample is unavailable. Try wind power or bring your own data.</p>}
    <StartProject key={`${template}:${intent ?? "new"}`} template={template} intent={intent} />
    <section className="start-options" aria-labelledby="start-own-data">
      <h2 id="start-own-data">Bring your own data</h2>
      <div>
        <Link href="/import?source=csv" className="secondary-action" prefetch={false}>Upload a file</Link>
        <Link href="/import?source=polymarket" className="secondary-action" prefetch={false}>Import from Polymarket</Link>
      </div>
    </section>
  </section>;
}
