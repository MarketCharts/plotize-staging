/** Versioned vocabulary for a future, explicitly approved first-party collector. */
export const funnelEvents = {
  landing_view: {origin: "client", trigger: "A public landing page becomes visible"},
  hero_cta_clicked: {origin: "client", trigger: "Visitor activates a hero action"},
  demo_started: {origin: "client", trigger: "The interactive player is ready after an explicit demo entry"},
  demo_interacted: {origin: "client", trigger: "Visitor changes a demo control or plays the preview"},
  example_template_selected: {origin: "client", trigger: "Visitor chooses a gallery starter"},
  signup_started: {origin: "client", trigger: "Visitor submits the signup form"},
  upgrade_clicked: {origin: "client", trigger: "Visitor activates an upgrade CTA"},
  signup_completed: {origin: "backend", trigger: "Account verification yields a verified identity for the first time"},
  first_project_created: {origin: "backend", trigger: "The owner’s first project transaction commits"},
  first_export_succeeded: {origin: "backend", trigger: "The owner’s first requested MP4 and artifact commit; exclude automatic previews"},
  checkout_started: {origin: "backend", trigger: "Stripe Checkout session ID is durably attached to the billing intent"},
  subscription_activated: {origin: "backend", trigger: "Reconciled subscription grants Pro for the first time"},
} as const;

export type FunnelEventName = keyof typeof funnelEvents;
export type FunnelOrigin = typeof funnelEvents[FunnelEventName]["origin"];
export type FunnelEvent<Origin extends FunnelOrigin> = {
  [Name in FunnelEventName]: typeof funnelEvents[Name]["origin"] extends Origin ? {version: 1; name: Name; origin: Origin} : never;
}[FunnelEventName];

// Review campaign slugs before adding them. Never retain arbitrary query values.
const campaignValues = {
  utm_source: ["tiktok", "instagram", "youtube", "linkedin", "reddit", "x", "newsletter"],
  utm_medium: ["social", "organic", "email", "referral", "paid_social"],
  utm_campaign: ["plotize_launch", "market_stories"],
} as const;

type Attribution = {[Key in keyof typeof campaignValues]?: typeof campaignValues[Key][number]};

export function readCampaignAttribution(search: string): Attribution {
  const query = new URLSearchParams(search);
  return Object.fromEntries(Object.entries(campaignValues).flatMap(([key, values]) => {
    const [value, ...duplicates] = query.getAll(key);
    return value && !duplicates.length && (values as readonly string[]).includes(value) ? [[key, value]] : [];
  }));
}
