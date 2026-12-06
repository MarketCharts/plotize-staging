const DEFAULT_API_URL = "http://127.0.0.1:8000";

export function apiBaseUrl(): string {
  if (typeof window !== "undefined") {
    return "/api/plotize";
  }
  const configuredUrl = process.env.PLOTIZE_API_URL ?? process.env.DATAREEL_API_URL;
  if (!configuredUrl && process.env.PLOTIZE_API_ENVIRONMENT === "staging") {
    throw new Error("Staging requires a private API origin");
  }
  return (configuredUrl ?? DEFAULT_API_URL).replace(/\/$/, "");
}
