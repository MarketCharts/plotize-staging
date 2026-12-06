export const publicTemplates = {
  wind: {title: "A week of wind power", poster: "/showcase/demo-wind-story.webp", description: "Illustrative wind-power data with a prepared highlight."},
  "gpt5-market": {title: "GPT-5 odds: August 7", poster: "/showcase/demo-market-story.webp", description: "Archived Polymarket prices with two source-checked release milestones."},
  "chip-rally": {title: "The chip rally, in 7 days", poster: "/showcase/creator-price.webp", description: "An illustrative price story."},
  "ev-race": {title: "Who wins the EV race?", poster: "/showcase/creator-race.webp", description: "An illustrative company ranking."},
  budget: {title: "Where the budget goes", poster: "/showcase/pie.webp", description: "An illustrative budget breakdown."},
  city: {title: "How a city moves", poster: "/showcase/donut.webp", description: "An illustrative commuting breakdown."},
  "reading-race": {title: "The reading race", poster: "/showcase/bar.webp", description: "An illustrative regional ranking."},
} as const;

export const demoStyles = {original: "Original", paper: "Paper", ink: "Midnight"} as const;
export const demoDatasets = ["wind", "gpt5-market"] as const satisfies readonly TemplateId[];
// Miniature samples use the existing template style backgrounds and series colors.
export const demoStyleSamples = {
  original: {background: "linear-gradient(145deg,#092923,#182943)", ink: "#d7f0e2", colors: ["#59c3b6", "#e55d3a", "#1f7a8c"]},
  paper: {background: "#F4EFE7", ink: "#172D38", colors: ["#00665D", "#A74923", "#5A4E8B"]},
  ink: {background: "#131A34", ink: "#E7ECFF", colors: ["#A7A9FD", "#FF986E", "#66D5C2"]},
} as const;
export const demoAccents = {original: "Original", mint: "Coastal", gold: "Golden hour", blue: "Orchard"} as const;
export const demoPalettes = {
  mint: {light: ["#007369", "#934517", "#4C5099"], dark: ["#66E0CE", "#FFC078", "#AEA7FF"]},
  gold: {light: ["#97520B", "#982958", "#24678B"], dark: ["#FFBE67", "#FF91BE", "#73D4FF"]},
  blue: {light: ["#355AC0", "#427320", "#AA3F38"], dark: ["#A3BAFF", "#B6E780", "#FFA38D"]},
} as const;
export const demoTitleLimit = 56;

export type TemplateId = keyof typeof publicTemplates;
export type DemoDraft = {
  template: TemplateId;
  style: keyof typeof demoStyles;
  accent: keyof typeof demoAccents;
  title: string;
  highlights: boolean;
};

export const isTemplateId = (value: unknown): value is TemplateId =>
  typeof value === "string" && Object.hasOwn(publicTemplates, value);

export const isDemoIntent = (value: unknown): value is string =>
  typeof value === "string" && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(value);

export function templateHref(template: TemplateId, intent?: string) {
  return `/start?template=${template}${intent ? `&intent=${intent}` : ""}`;
}

export function onboardingDestination(value: string) {
  const url = new URL(value, "https://internal.invalid");
  if (url.pathname !== "/start") return null;
  const template = url.searchParams.get("template");
  const intent = url.searchParams.get("intent");
  if (isTemplateId(template)) return templateHref(template, isDemoIntent(intent) ? intent : undefined);
  return "/start";
}

export function readDemoDraft(intent: string, template: TemplateId): DemoDraft | null {
  try {
    const raw = localStorage.getItem("plotize:demo-draft");
    if (!raw) return null;
    const {at, key, draft} = JSON.parse(raw);
    if (key !== intent || !Number.isFinite(at) || Date.now() - at > 86_400_000 ||
        draft.template !== template || typeof draft.title !== "string" || draft.title.length > demoTitleLimit ||
        /[\p{C}\p{Zl}\p{Zp}]/u.test(draft.title) || typeof draft.highlights !== "boolean" ||
        !Object.hasOwn(demoStyles, draft.style) || !Object.hasOwn(demoAccents, draft.accent)) return null;
    return draft;
  } catch { return null; }
}

export function saveDemoDraft(intent: string, draft: DemoDraft) {
  try { localStorage.setItem("plotize:demo-draft", JSON.stringify({at: Date.now(), key: intent, draft})); }
  catch { /* The template still survives a redirect when storage is disabled. */ }
}
