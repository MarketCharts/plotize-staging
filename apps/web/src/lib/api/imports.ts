import type { components } from "./schema";

import { apiBaseUrl } from "./config";

export type ImportReview = components["schemas"]["ImportReviewResponse"];
export type ProjectCreation = components["schemas"]["ProjectCreationResponse"];
export type PolymarketImport = components["schemas"]["PolymarketProjectRequest"];
export type PolymarketPreview = components["schemas"]["PolymarketPreviewResponse"];
export type PolymarketRange = components["schemas"]["PolymarketRangeResponse"];

export class ImportRequestError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export type TableParsingOptions = {
  delimiter?: string | null;
  header_row?: number | null;
  date_format?: "mdy" | "dmy" | null;
};

export function createTemplateProject(payload: components["schemas"]["TemplateProjectRequest"]) {
  return request<components["schemas"]["TemplateProjectResponse"]>("/v1/projects/from-template", {
    method: "POST", body: JSON.stringify(payload), headers: {"content-type": "application/json"},
    signal: AbortSignal.timeout(20_000),
  });
}

export async function resumeImport(id: string): Promise<ImportReview> {
  return request(`/v1/import-reviews/${encodeURIComponent(id)}`, {method: "GET"});
}

export async function saveImportSelection(id: string, selection: Record<string, unknown>): Promise<ImportReview> {
  return request(`/v1/import-reviews/${encodeURIComponent(id)}/selection`, {
    method: "PUT", body: JSON.stringify({selection}), headers: {"content-type": "application/json"},
  });
}

export async function commitImport(id: string, selection: Record<string, unknown>): Promise<ProjectCreation> {
  return request(`/v1/import-reviews/${encodeURIComponent(id)}/project`, {
    method: "POST", body: JSON.stringify({selection}), headers: {"content-type": "application/json"},
  });
}

export async function reviewCsv(file: File, options?: TableParsingOptions): Promise<ImportReview> {
  const body = new FormData();
  body.append("file", file);
  if (options) body.append("options", JSON.stringify(options));
  return request("/v1/import-reviews/csv", { method: "POST", body });
}

export async function reviewCsvFiles(files: File[], options?: TableParsingOptions): Promise<ImportReview> {
  const body = new FormData();
  files.forEach((file) => body.append("files", file));
  if (options) body.append("options", JSON.stringify(options));
  return request("/v1/import-reviews/csv-files", { method: "POST", body });
}

export async function reviewTable(text: string, options?: TableParsingOptions): Promise<ImportReview> {
  return request("/v1/import-reviews/table", {
    method: "POST",
    body: JSON.stringify({ text, ...options }),
    headers: { "content-type": "application/json" },
  });
}

export async function reviewPolymarket(
  payload: PolymarketImport,
): Promise<ImportReview> {
  return request("/v1/import-reviews/polymarket", {
    method: "POST",
    body: JSON.stringify(payload),
    headers: { "content-type": "application/json" },
  });
}

export async function previewPolymarket(url: string): Promise<PolymarketPreview> {
  return request("/v1/imports/polymarket/preview", {
    method: "POST",
    body: JSON.stringify({ url }),
    headers: { "content-type": "application/json" },
  });
}

export async function getPolymarketRange(options: {
  preview_id: string;
  selected_market_ids: string[];
  outcome: "yes" | "no" | "both";
}): Promise<PolymarketRange> {
  return request("/v1/imports/polymarket/range", {
    method: "POST",
    body: JSON.stringify(options),
    headers: { "content-type": "application/json" },
  });
}

export async function createCsvProject(
  file: File,
  options: Record<string, unknown>,
): Promise<ProjectCreation> {
  const body = new FormData();
  body.append("file", file);
  body.append("options", JSON.stringify(options));
  return request("/v1/projects/csv", { method: "POST", body });
}

export async function createCsvFilesProject(
  files: File[],
  options: Record<string, unknown>,
): Promise<ProjectCreation> {
  const body = new FormData();
  files.forEach((file) => body.append("files", file));
  body.append("options", JSON.stringify(options));
  return request("/v1/projects/csv-files", { method: "POST", body });
}

export async function createTableProject(
  options: Record<string, unknown>,
): Promise<ProjectCreation> {
  return request("/v1/projects/table", {
    method: "POST",
    body: JSON.stringify(options),
    headers: { "content-type": "application/json" },
  });
}

export async function createPolymarketProject(
  payload: PolymarketImport,
): Promise<ProjectCreation> {
  return request("/v1/projects/polymarket", {
    method: "POST",
    body: JSON.stringify(payload),
    headers: { "content-type": "application/json" },
  });
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${path}`, {
    ...init,
    cache: "no-store",
  });
  if (response.ok) {
    return (await response.json()) as T;
  }
  const problem = (await response.json().catch(() => null)) as {
    detail?: unknown;
  } | null;
  throw new ImportRequestError(
    typeof problem?.detail === "string"
      ? problem.detail
      : "The API could not complete this request.",
    response.status,
  );
}
