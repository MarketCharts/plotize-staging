import Link from "next/link";
import {Suspense} from "react";
import {CreatorReels} from "@/components/CreatorReels";
import {FeatureDemos, WorkflowDemo} from "@/components/MarketingDemos";
import {PublicDemo} from "@/components/PublicDemo";
import {MarketingFAQ, MarketingFooter, PlanComparison, publicMetadata} from "@/components/Marketing";
import {marketingCopy} from "@/lib/marketing";
import {homeExamples, marketingAssets} from "@/lib/marketing-assets";

export const metadata = publicMetadata("/", "From raw data to ready-to-post videos",
  "Import data, uncover key events, and create stunning animated charts in minutes.");

export default function HomePage() {
  return <div className="marketing creator-home">
    <section className="plot-hero" aria-labelledby="home-title">
      <div className="hero-copy">
        <h1 id="home-title">{marketingCopy.hero[0]} <span>{marketingCopy.hero[1]}</span></h1>
        <p>{marketingCopy.description}</p>
        <div className="marketing-actions">
          <Link className="primary-action" href={marketingCopy.demoHref} data-funnel-event="hero_cta_clicked">{marketingCopy.demoAction}</Link>
          <Link className="secondary-action" href="#showcase">Watch examples</Link>
        </div>
        <p className="hero-reassurance">No credit card required</p>
      </div>
      <CreatorReels />
    </section>
    <PublicDemo />
    <WorkflowDemo />
    <FeatureDemos />
    <section id="showcase" tabIndex={-1} className="marketing-band showcase-band" aria-labelledby="charts">
      <div className="marketing-shell">
        <p className="eyebrow">Made in Plotize</p><h2 id="charts">See what you could publish.</h2>
        <div className="marketing-chart-links">
          {homeExamples.map(id => {
            const example = marketingAssets[id];
            return <Link key={id} href={`/examples#${id}`} prefetch={false}>
              <img src={example.poster} width={example.width} height={example.height} loading="lazy" alt="" />
              <span>{example.title} <span aria-hidden="true">&rarr;</span></span>
            </Link>;
          })}
        </div>
        <Link href="/examples" className="text-link" prefetch={false}>Explore the video gallery</Link>
      </div>
    </section>
    <section id="plans" className="marketing-band marketing-shell" aria-labelledby="home-plans">
      <p className="eyebrow">Plans</p><h2 id="home-plans">Start for free. Upgrade when you need more.</h2>
      <Suspense fallback={<p role="status">Loading plans...</p>}><PlanComparison compact /></Suspense>
      <Link href="/pricing" className="text-link" prefetch={false}>See the full plan comparison</Link>
    </section>
    <MarketingFAQ />
    <section className="marketing-band final-cta"><div className="marketing-shell">
      <div><h2>Make your next video from data.</h2><p>No credit card required to start.</p></div>
      <Link href={marketingCopy.startHref} className="primary-action" prefetch={false}>{marketingCopy.startAction}</Link>
    </div></section>
    <MarketingFooter />
  </div>;
}
