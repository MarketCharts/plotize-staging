import Link from "next/link";
import {ChartShowcase} from "./ChartShowcase";
import {DemoCompare, DemoSequence} from "./DemoSequence";
import {templateHref} from "@/lib/public-templates";
import {featureMedia, marketingAssets, photoCredit, type MarketingAssetId} from "@/lib/marketing-assets";
import samples from "@/lib/marketing-samples.json";

function ProductStill({id}: {id: MarketingAssetId}) {
  const asset = marketingAssets[id];
  return <img className="demo-still" src={asset.poster} width={asset.width}
    height={asset.height} alt={asset.title} loading="lazy" />;
}

function DataTable({columns, rows, label}: {columns: string[]; rows: string[][]; label: string}) {
  return <table className="demo-data-table" aria-label={label}>
    <thead><tr>{columns.map(column => <th key={column} scope="col">{column}</th>)}</tr></thead>
    <tbody>{rows.map(([row, ...values]) => <tr key={row}>
      <th scope="row">{row}</th>{values.map((value, index) => <td key={columns[index + 1]}>{value}</td>)}
    </tr>)}</tbody>
  </table>;
}

function DemoPanel({step, title, asset, children}: {
  step: string; title: string; asset?: MarketingAssetId; children?: React.ReactNode;
}) {
  return <div className={asset ? "demo-panel demo-panel-with-chart" : "demo-panel"}>
    <div className="demo-panel-copy"><p className="eyebrow">{step}</p><h3>{title}</h3>{children}</div>
    {asset && <ProductStill id={asset} />}
  </div>;
}

export function WorkflowDemo() {
  const media = featureMedia.workflow;
  return <section className="marketing-band creator-transform" aria-labelledby="transform-title">
    <div className="marketing-shell">
      <p className="eyebrow">From input to output</p>
      <h2 id="transform-title">From spreadsheet to scroll-stopping.</h2>
      <p>One dataset. One finished video.</p>
      <DemoSequence name="Spreadsheet to video" auto result={<>
        <p className="eyebrow">Ready to post</p><ChartShowcase id={media.video} />
      </>} frames={[
        {label: "Data", content: <DemoPanel step="01 / Data" title="A week of wind power">
          <DataTable columns={samples.wind[0]!} rows={samples.wind.slice(1, 5)} label="Wind power observations" />
        </DemoPanel>},
        {label: "Chart", content: <DemoPanel step="02 / Chart" title="Three regions, one timeline" asset={media.chart}>
          <p>See who leads and when it changes.</p>
        </DemoPanel>},
        {label: "Design", content: <DemoPanel step="03 / Design & highlights" title="North takes the lead" asset={media.design}>
          <p>Give the story a look, then highlight the moment that matters.</p>
        </DemoPanel>},
        {label: "Video", content: <DemoPanel step="04 / Video" title="Ready for your feed.">
          <Link href={templateHref("wind")} className="text-link" prefetch={false}>Try this sample</Link>
        </DemoPanel>},
      ]} />
    </div>
  </section>;
}

export function FeatureDemos() {
  const market = samples.market;
  return <div id="features" className="feature-demos" tabIndex={-1}>
    <section className="marketing-band marketing-shell market-demo" aria-labelledby="market-title">
      <p className="eyebrow">Polymarket on Pro</p>
      <h2 id="market-title">Paste a market link. Create a video.</h2>
      <p>Turn changing odds into a recap for your audience.</p>
      <DemoSequence name="Market link to video" result={<>
        <p className="eyebrow">From the market to your feed</p><ChartShowcase id={featureMedia.market} />
      </>} frames={[
        {label: "Market link", content: <DemoPanel step="01 / Paste a link" title="Will GPT-5 be released on August 7?">
          <p className="demo-url"><span className="sr-only">Pasted URL: </span><code>{market.url}</code></p>
          <p>Historical snapshot · {market.range}</p>
        </DemoPanel>},
        {label: "Price history", content: <DemoPanel step="02 / Import history" title="See how the odds changed">
          <p>From <strong>{Number(market.observations[0]![1]) * 100}%</strong> to <strong>{Number(market.observations.at(-1)![1]) * 100}%</strong> in this snapshot.</p>
        </DemoPanel>},
        {label: "Video", content: <DemoPanel step="03 / Publish" title="A market recap, ready to share.">
          <Link href={templateHref("gpt5-market")} className="text-link" prefetch={false}>Try the archived market</Link>
        </DemoPanel>},
      ]} />
      <p className="demo-credit">Historical snapshot, not live odds. <a href={market.url}>Source: Polymarket</a></p>
    </section>
    <section className="marketing-band research-demo" aria-labelledby="research-title">
      <div className="marketing-shell demo-split">
        <div>
          <p className="eyebrow">AI Research on Pro</p>
          <h2 id="research-title">Turn charts into stories.</h2>
          <p>Find relevant events, check the sources, and show them on the timeline.</p>
          <ul className="demo-sources">{market.events.map(event => <li key={event.date}>
            <time dateTime={event.date}>Aug {Number(event.date.slice(-2))}, 2025</time>
            <a href={event.url}>{event.title}</a><span>{event.publisher}</span>
          </li>)}</ul>
          <p className="demo-credit">Prepared from published sources. The releases add context, not proof of what moved the odds.</p>
        </div>
        <DemoCompare name="Research comparison" initial={1} frames={[
          {label: "Plain chart", content: <ProductStill id={featureMedia.research.before} />},
          {label: "With events", content: <ChartShowcase id={featureMedia.research.after} />},
        ]} />
      </div>
    </section>
    <section className="marketing-band marketing-shell demo-split style-demo" aria-labelledby="style-title">
      <div>
        <p className="eyebrow">Design</p>
        <h2 id="style-title">One dataset. Your own style.</h2>
        <p>Build a look your audience recognizes, from bold titles and series logos to landscape layouts.</p>
      </div>
      <DemoCompare name="Chart styles" frames={Object.entries(featureMedia.styles).map(([label, id]) => ({
        label,
        thumbnail: marketingAssets[id].poster,
        content: <><ProductStill id={id} />
          {label === "Photo & icons" && <a className="demo-credit" href={photoCredit.href}>{photoCredit.label}</a>}</>,
      }))} />
    </section>
  </div>;
}
