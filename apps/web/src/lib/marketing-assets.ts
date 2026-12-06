import samples from "./marketing-samples.json";
import type {TemplateId} from "./public-templates";

type Source = {label: string; href: string};
type Dataset = "wind" | "gpt5-market" | "illustrative";
export type MarketingAsset = {
  id: string;
  video?: string;
  poster: string;
  title: string;
  category: string;
  dataset: Dataset;
  width: number;
  height: number;
  tags: readonly string[];
  sources?: readonly Source[];
  attribution?: string;
};

const marketSource = {label: "Polymarket · August 7 Yes contract", href: samples.market.url};
export const photoCredit = {
  label: "Courtney Celley / USFWS (public domain)",
  href: "https://commons.wikimedia.org/wiki/File:Wind_turbines_(54091269945).jpg",
};

function media(id: string, title: string, category: string, dataset: Dataset, options: {
  still?: boolean; wide?: boolean; tags?: readonly string[]; sources?: readonly Source[];
  stream?: string; poster?: string; dimensions?: readonly [number, number]; attribution?: string;
} = {}): MarketingAsset {
  const [width, height] = options.dimensions ?? (options.wide ? [640, 360] : [480, 854]);
  return {
    id, title, category, dataset, poster: options.poster ?? `/showcase/${id}.webp`,
    video: options.still ? undefined : `/showcase/${options.stream ?? id}.mp4`,
    width, height, tags: options.tags ?? [], sources: options.sources, attribution: options.attribution,
  };
}

export const marketingAssets = {
  "creator-price": media("creator-price", "The chip rally, in 7 days", "Price story", "illustrative", {tags: ["finance", "line"]}),
  "creator-odds": media("creator-odds", "Which launch window leads?", "Market odds", "illustrative", {tags: ["probability", "line"], stream: "creator-odds-stream"}),
  "creator-race": media("creator-race", "Who wins the EV race?", "Ranking race", "illustrative", {tags: ["bar race", "companies"]}),
  line: media("line", "A week of wind power", "Energy", "wind", {tags: ["line", "icons"]}),
  bar: media("bar", "The reading race", "Regional rankings", "illustrative", {tags: ["bar race"]}),
  pie: media("pie", "Where the budget goes", "Budget breakdown", "illustrative", {tags: ["pie"]}),
  donut: media("donut", "How a city moves", "City statistics", "illustrative", {tags: ["donut"]}),
  "demo-market": media("demo-market", "GPT-5 odds: August 7", "Polymarket", "gpt5-market", {sources: [marketSource], tags: ["historical", "probability"]}),
  "demo-market-story": media("demo-market-story", "GPT-5 odds with release milestones", "Technology & AI", "gpt5-market", {
    sources: [marketSource, ...samples.market.events.map(event => ({label: event.title, href: event.url}))],
    tags: ["historical", "research highlights"],
  }),
  "demo-wind-chart": media("demo-wind-chart", "Default wind power chart", "Clean", "wind", {still: true, tags: ["line", "solid"]}),
  "demo-wind-studio": media("demo-wind-studio", "Wind power studio style", "Studio", "wind", {still: true, tags: ["gradient", "title stroke"]}),
  "demo-wind-story": media("demo-wind-story", "Wind power with a movement highlight", "Energy", "wind", {tags: ["vertical", "manual highlight"]}),
  "demo-wind-photo": media("demo-wind-photo", "Wind power with a photo and series icons", "Photo & icons", "wind", {
    still: true, tags: ["background image", "icons"], sources: [photoCredit],
  }),
  "demo-wind-editorial": media("demo-wind-editorial", "Wind power as a landscape bar chart", "Editorial", "wind", {
    still: true, wide: true, tags: ["bar", "16:9"],
  }),
} as const;

export type MarketingAssetId = keyof typeof marketingAssets;
export const creatorReels = ["creator-price", "demo-wind-story", "creator-race"] as const;
export const featuredReel: typeof creatorReels[number] = "demo-wind-story";
export const gallery: Partial<Record<MarketingAssetId, TemplateId | null>> = {
  "demo-market-story": "gpt5-market", "creator-price": "chip-rally", "creator-race": "ev-race",
  "demo-wind-story": "wind", pie: "budget", donut: "city", bar: "reading-race",
};

export const homeExamples = ["demo-market-story", "creator-price", "creator-race", "donut"] as const;
export const featureMedia = {
  workflow: {chart: "demo-wind-chart", design: "demo-wind-studio", video: "demo-wind-story"},
  market: "demo-market",
  research: {before: "demo-market", after: "demo-market-story"},
  styles: {"Clean": "demo-wind-chart", "Studio": "demo-wind-studio", "Photo & icons": "demo-wind-photo", "Editorial": "demo-wind-editorial"},
  exportComparison: "demo-wind-story",
} as const satisfies Record<string, MarketingAssetId | Record<string, MarketingAssetId>>;

// Add matched, approved export stills together; the fallback simulates the badge only.
export const exportStills: {free: string; pro: string} | null = null;
