import "server-only";
import {headers} from "next/headers";
import {NextRequest} from "next/server";
import {authConfig, hostedMode} from "@/lib/auth/config";
import {proxyApi} from "./proxy";
import {ApiRequestError, getProject, type ProjectRead} from "./projects";

/** Keep server-rendered workflow navigation on the same verified API path. */
export async function getServerProject(projectId: string): Promise<ProjectRead> {
  if (!hostedMode()) return getProject(projectId);
  const incoming = await headers();
  const origin = authConfig().origins.find(value => new URL(value).host === incoming.get("host"));
  if (!origin) throw new ApiRequestError("Untrusted application origin", 403);
  const request = new NextRequest(`${origin}/api/plotize/v1/projects/${encodeURIComponent(projectId)}`, {
    headers: {cookie: incoming.get("cookie") ?? ""},
  });
  const response = await proxyApi(request, {params: Promise.resolve({path: ["v1", "projects", projectId]})});
  if (!response.ok) throw new ApiRequestError("The project could not be loaded.", response.status);
  return response.json();
}
