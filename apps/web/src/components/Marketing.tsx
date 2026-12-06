import type {Metadata} from "next";
import Link from "next/link";
import {apiBaseUrl} from "@/lib/api/config";
import type {components} from "@/lib/api/schema";
import {hostedMode} from "@/lib/auth/config";
import {marketingCopy, publicIndexingEnabled, publicOrigin} from "@/lib/marketing";
import {exportStills, featureMedia, marketingAssets} from "@/lib/marketing-assets";

export function publicMetadata(path: string, title: string, description: string): Metadata {
  const origin = publicOrigin();
  const canonical = origin ? new URL(path, origin) : undefined;
  const index = publicIndexingEnabled();
  return {
    title: `${title} | Plotize`, description, alternates: canonical ? {canonical} : undefined,
    robots: {index, follow: index},
    openGraph: {title, description, url: canonical, siteName: "Plotize", type: "website",
      images: origin ? [{url: new URL("/showcase/hero.png", origin), alt: "Plotize animated chart preview"}] : []},
  };
}

export function MarketingFooter() {
  const hosted = hostedMode();
  return <footer className="marketing-footer"><div className="marketing-shell footer-layout">
    <Link href="/" className="brand"><img src="/brand/plotize-icon.svg" alt="" width="28" height="28" />Plotize</Link>
    <nav aria-label="Product"><Link href="/examples" prefetch={false}>Examples</Link><Link href="/pricing" prefetch={false}>Pricing</Link></nav>
    <nav aria-label="Workspace"><Link href="/dashboard" prefetch={false}>Dashboard</Link><Link href={hosted ? "/account" : "/projects"} prefetch={false}>{hosted ? "Account" : "Projects"}</Link></nav>
    <nav aria-label="Legal"><Link href="/privacy" prefetch={false}>Privacy</Link><Link href="/terms" prefetch={false}>Terms</Link><Link href="/legal" prefetch={false}>Legal notice</Link></nav>
  </div></footer>;
}

type Catalog = components["schemas"]["PublicPlanCatalog"];
type Plan = components["schemas"]["PublicPlan"];
let lastCatalog: {until: number; value: Catalog} | undefined;
let catalogRequest: Promise<Catalog | undefined> | undefined;

async function fetchCatalog(): Promise<Catalog | undefined> {
  try {
    const response = await fetch(`${apiBaseUrl()}/v1/public/plans`, {
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(2000),
    });
    if (response.ok) return await response.json() as Catalog;
  } catch { /* Render an honest unavailable state instead of guessed allowances. */ }
}

function planCatalog() {
  if (lastCatalog && lastCatalog.until > Date.now()) return Promise.resolve(lastCatalog.value);
  // Only successful, anonymous catalog responses get a short, hard TTL.
  return catalogRequest ??= fetchCatalog().then(value => {
    lastCatalog = value ? {until: Date.now() + 60_000, value} : undefined;
    return value;
  }).finally(() => {catalogRequest = undefined;});
}

const format = new Intl.NumberFormat("en", {maximumFractionDigits: 1});
const primaryRows: [string, (p: Plan, plan: "free" | "pro") => string][] = [
  ["Video watermark", p => p.watermark ? "Included" : "No watermark"],
  ["Video quality", p => `${p.short_edge}p · up to ${p.fps} FPS`],
  ["Video length", p => `Up to ${p.duration} seconds`],
  ["MP4 exports", p => `${p.mp4} per month`],
  ["AI Research", p => p.ai_research ? `${p.ai_research} requests per month` : "Not included"],
  ["Live Polymarket import", (_, plan) => plan === "pro" ? "Included" : "Not included"],
  ["Saved projects", p => format.format(p.projects)],
];
const otherRows: typeof primaryRows = [
  ["Maximum video dimensions", p => `${p.short_edge} x ${p.long_edge} px`],
  ["AI title requests", p => `${p.ai_title} per month`],
  ["Private storage", p => p.storage >= 1e9 ? `${format.format(p.storage / 1e9)} GB` : `${format.format(p.storage / 1e6)} MB`],
  ["PNG renders", p => `${p.png} per month`],
  ["HTML exports", p => `${p.html} per month`],
];

function Allowances({free, pro, caption, rows}: {free: Plan; pro: Plan; caption: string; rows: typeof primaryRows}) {
  return <table className="plan-comparison"><caption className="sr-only">{caption}</caption>
    <thead><tr><th scope="col">Allowance</th><th scope="col">Free</th><th scope="col">Pro</th></tr></thead>
    <tbody>{rows.map(([label, value]) => <tr key={label}>
      <th scope="row">{label}</th><td>{value(free, "free")}</td><td>{value(pro, "pro")}</td>
    </tr>)}</tbody>
  </table>;
}

function ExportComparison({free, pro}: {free?: Plan; pro?: Plan}) {
  const asset = marketingAssets[featureMedia.exportComparison];
  return <section className="export-comparison" aria-labelledby="export-comparison-title">
    <div><p className="eyebrow">Free vs. Pro</p>
      <h2 id="export-comparison-title">Same story. Your branding.</h2>
      <p>{exportStills ? "Two exports of the same video."
        : "The same frame with and without the Plotize watermark. Image quality is shown equally here."}</p>
    </div>
    <div className="export-pair">
      {(["free", "pro"] as const).map(plan => {
        const watermarked = plan === "free";
        const limit = watermarked ? free : pro;
        return <figure key={plan}>
          <div className="export-frame">
            <img src={exportStills?.[plan] ?? asset.poster} width={asset.width} height={asset.height} alt={asset.title} loading="lazy" />
            {watermarked && !exportStills && <span className="sample-watermark" aria-label="Plotize watermark">
              <svg aria-hidden="true" width="1em" height="1em" viewBox="0 0 24 24"><path d="M3 19 9 12 14 15 21 5 M16 5h5v5"
                fill="none" stroke="#9fe8d9" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
              Plotize
            </span>}
          </div>
          <figcaption><strong>{watermarked ? "Free" : "Pro"}</strong>
            <span>{watermarked ? "Plotize watermark" : "No Plotize watermark"}</span>
            {limit && <small>Up to {limit.short_edge}p · {limit.fps} FPS</small>}
          </figcaption>
        </figure>;
      })}
    </div>
  </section>;
}

export async function PlanComparison({compact = false}: {compact?: boolean}) {
  const hosted = hostedMode();
  const catalog = hosted ? await planCatalog() : undefined;
  const free = catalog?.plans?.free, pro = catalog?.plans?.pro;
  const Heading = compact ? "h3" : "h2";
  const cents = catalog?.pro_monthly_cents;
  const price = pro && typeof cents === "number" && Number.isSafeInteger(cents) && cents > 0
    ? new Intl.NumberFormat("en-IE", {style: "currency", currency: "EUR"}).format(cents / 100) : null;
  return <>
    <div className="marketing-plans">
      <article><Heading>Free</Heading><p className="plan-price">&euro;0 <small>/ month</small></p>
        <p className="plan-purpose">Explore and create</p>
        <p>Try your first data story. Import your own data, design a chart, and share it as a video.</p>
        <Link className="secondary-action" href={compact ? marketingCopy.startHref : "/#demo"} prefetch={false}>
          {compact ? marketingCopy.startAction : marketingCopy.demoAction}
        </Link></article>
      <article className="plan-pro"><Heading>Pro</Heading>{price && <p className="plan-price">{price} <small>/ month</small></p>}
        <p className="plan-purpose">For serious content creators</p>
        <p>Publish without a watermark, make longer videos, and find sourced events with AI Research.</p>
        {price && catalog?.checkout_enabled ? <Link className="primary-action" href="/account" prefetch={false} data-funnel-event="upgrade_clicked">{marketingCopy.upgradeAction}</Link> :
          hosted ? <p className="plan-note">{catalog ? "Pro checkout isn’t available right now." : "Current pricing is temporarily unavailable."}</p> : null}</article>
    </div>
    {free && pro ? <><Allowances free={free} pro={pro} rows={primaryRows} caption="Free and Pro plan allowances" />
      {!compact && <details className="plan-details"><summary>See all allowances</summary><Allowances free={free} pro={pro} rows={otherRows} caption="Additional plan allowances" /></details>}</> :
      !hosted && <p className="plan-note">You’re using the local editor. Hosted plans and checkout aren’t available here.</p>}
    {price && !compact && <p className="plan-note">Pro is billed monthly and renews until cancelled. Manage cancellation in Account; the billing portal shows when it takes effect. Free export and AI allowances reset by calendar month. Pro allowances follow the billing period.</p>}
    {!compact && (free?.watermark ?? true) && !(pro?.watermark ?? false) && <ExportComparison free={free} pro={pro} />}
  </>;
}

const questions = [
  ["Do I need video editing experience?", "No. Choose a chart, adjust its design, and export an MP4. Try the interactive demo before creating an account."],
  ["What can I import?", "Upload CSV, TSV and other delimited text files or paste a table. Pro also supports importing directly from Polymarket links."],
  ["Can I make videos for TikTok, Reels, and Shorts?", "Yes. Choose the 9:16 vertical layout and download an MP4. You upload the video yourself."],
  ["Can I customize the design?", "Yes. Change colors, fonts, chart labels, highlights, and aspect ratio in the editor."],
  ["What does AI Research do?", "On Pro, it suggests relevant external events with sources for you to review. It does not prove what caused a change in your data, and you can make a video without AI."],
  ["Can other visitors see my uploaded data?", "Hosted projects and their original uploads are associated with your account, not published in the gallery. If you share a downloaded video or HTML file, its contents go with it."],
  ["What is included in Free?", "Import your own data, save projects, edit charts, and export within the Free limits above. Free MP4s include a Plotize watermark."],
  ["Can I cancel Pro?", "Manage your subscription in Account. The billing portal shows when cancellation will take effect."],
] as const;

export function MarketingFAQ() {
  return <section id="faq" className="marketing-band marketing-shell faq" aria-labelledby="faq-title">
    <h2 id="faq-title">Frequently asked questions</h2>
    <div className="faq-grid">{questions.map(([question, answer]) => <details key={question}>
      <summary>{question}</summary><p>{answer}</p>
    </details>)}</div>
  </section>;
}
