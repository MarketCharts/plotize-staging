import samples from "./marketing-samples.json";

export const sampleTable = samples.wind.map(row => row.join(",")).join("\n");

export const demoHref = "/import?example=wind";

export const marketingCopy = {
  hero: ["From raw data to", "ready-to-post videos."],
  description: "Turn a spreadsheet into a shareable chart video.",
  demoAction: "Try interactive demo",
  startAction: "Start creating free",
  workspaceAction: "Open workspace",
  exampleAction: "Create a video like this",
  upgradeAction: "Upgrade to Pro",
  demoHref: "#demo",
  startHref: "/start?join=1",
} as const;

export const publicPages = ["/", "/examples", "/pricing"];

export function publicOrigin(): URL | undefined {
  const value = process.env.PLOTIZE_PUBLIC_URL ?? process.env.DATAREEL_PUBLIC_URL;
  if (!value) return;
  try {
    const url = new URL(value);
    if (["http:", "https:"].includes(url.protocol) && url.origin === value.replace(/\/$/, "")) return url;
  } catch { /* Invalid configuration must not create canonical URLs. */ }
}

export function publicIndexingEnabled() {
  const url = publicOrigin();
  return process.env.PLOTIZE_API_ENVIRONMENT !== "staging" && process.env.PLOTIZE_INDEX_PUBLIC === "true"
    && url?.protocol === "https:" && !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
}
