import Link from "next/link";
import {ChartShowcase} from "@/components/ChartShowcase";
import {MarketingFooter, publicMetadata} from "@/components/Marketing";
import {gallery, marketingAssets, type MarketingAssetId} from "@/lib/marketing-assets";
import {templateHref} from "@/lib/public-templates";
import {marketingCopy} from "@/lib/marketing";

export const metadata = publicMetadata("/examples", "Chart examples", "Explore Plotize line, bar race, pie and donut animations.");

export default function Examples() {
  return <div className="marketing">
    <section className="marketing-shell marketing-band">
      <p className="eyebrow">Plotize gallery</p>
      <h1>Videos worth making</h1>
      <p className="commercial-lede">Historical markets and illustrative stories, rendered in Plotize.</p>
      <div className="examples-grid creator-gallery">{Object.entries(gallery).map(([key, template]) => {
        const id = key as MarketingAssetId;
        const example = marketingAssets[id];
        return <article id={id} key={id}>
          <ChartShowcase id={id} />
          <p className="eyebrow">{example.category}</p><h2>{example.title}</h2>
          <p className="gallery-source">{example.sources?.[0]
            ? <a href={example.sources[0].href}>Source: {example.sources[0].label}</a>
            : example.attribution ?? (
              example.dataset === "gpt5-market" ? "Historical market data" : "Illustrative data"
            )}</p>
          {example.sources && example.sources.length > 1 && <p className="gallery-source">
            {example.sources.slice(1).map(source => <a key={source.href} href={source.href}>{source.label}</a>)}
          </p>}
          {template ? <Link className="text-link" href={templateHref(template)} data-funnel-event="example_template_selected"
            aria-label={`Create a video like this: ${example.title}`} prefetch={false}>{marketingCopy.exampleAction}</Link>
            : <Link className="text-link" href={marketingCopy.startHref} prefetch={false}>{marketingCopy.startAction}</Link>}
        </article>;
      })}</div>
      <Link className="primary-action" href={templateHref("wind")} prefetch={false}>Try the wind power dataset</Link>
    </section>
    <MarketingFooter />
  </div>;
}
