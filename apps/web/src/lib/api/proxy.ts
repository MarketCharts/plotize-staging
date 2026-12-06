import {NextRequest, NextResponse} from "next/server";
import {apiBaseUrl} from "./config";
import {hostedMode, mutationOriginAllowed} from "@/lib/auth/config";
import type {requestAuth as createRequestAuth} from "@/lib/auth/server";

function failure(status: number, code: string, detail: string) {
  return NextResponse.json({status, code, detail}, {status, headers: {"Cache-Control": "private, no-store"}});
}

export async function proxyApi(request: NextRequest, context: {params: Promise<{path: string[]}>}) {
  let auth: ReturnType<typeof createRequestAuth> | undefined;
  let tooLarge = false;
  try {
    const {path} = await context.params;
    if (["v1/webhooks/stripe", "v1/ready"].includes(path.join("/"))) return failure(404, "not_found", "Not found.");
    if (path.some(part => part === "." || part === "..")) return failure(400, "invalid_path", "Invalid request path.");
    const headers = new Headers();
    for (const name of ["accept", "content-type", "x-request-id", "range", "if-range"]) {
      const value = request.headers.get(name);
      if (value) headers.set(name, value);
    }
    const mutation = !["GET", "HEAD", "OPTIONS"].includes(request.method);
    if (hostedMode()) {
      if (mutation && !mutationOriginAllowed(request)) return failure(403, "origin_rejected", "Refresh this page and try again.");
      const {requestAuth} = await import("@/lib/auth/server");
      auth = requestAuth(request);
      const session = await auth.verifiedSession();
      const publicSystem = request.method === "GET" && ["v1/health", "v1/version"].includes(path.join("/"));
      if (!session && !publicSystem) return auth.apply(failure(401, "authentication_required", "Sign in to continue."));
      if (session) headers.set("Authorization", `Bearer ${session.accessToken}`);
    }
    const maximum = Number(process.env.PLOTIZE_PROXY_MAX_REQUEST_BYTES ?? 23_068_672);
    const timeout = Number(process.env.PLOTIZE_PROXY_TIMEOUT_SECONDS ?? 300);
    if (!Number.isInteger(maximum) || maximum < 1 || maximum > 32 * 1024 * 1024 || !Number.isFinite(timeout) || timeout < 1 || timeout > 900) throw new Error("Invalid proxy limits");
    const declared = request.headers.get("content-length");
    if (declared && (!/^\d+$/.test(declared) || Number(declared) > maximum)) return auth?.apply(failure(413, "request_too_large", "The upload is too large.")) ?? failure(413, "request_too_large", "The upload is too large.");
    const controller = new AbortController();
    const signal = AbortSignal.any([request.signal, controller.signal, AbortSignal.timeout(timeout * 1000)]);
    let count = 0;
    const body = mutation && request.body ? request.body.pipeThrough(new TransformStream<Uint8Array, Uint8Array>({
      transform(chunk, target) {
        count += chunk.byteLength;
        if (count > maximum) { tooLarge = true; controller.abort(); throw new Error("Upload limit exceeded"); }
        target.enqueue(chunk);
      },
    })) : undefined;
    const upstream = await fetch(`${apiBaseUrl()}/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`, {
      method: request.method, headers, body, cache: "no-store", redirect: "error", signal,
      ...(body ? {duplex: "half"} : {}),
    });
    const responseHeaders = new Headers();
    for (const name of ["content-type", "content-length", "content-disposition", "content-security-policy", "x-content-type-options", "accept-ranges", "content-range", "x-request-id"]) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    if (upstream.headers.has("content-encoding")) responseHeaders.delete("content-length");
    responseHeaders.set("Cache-Control", "private, no-store");
    responseHeaders.set("Vary", "Cookie, Authorization");
    const response = new NextResponse(upstream.body, {status: upstream.status, headers: responseHeaders});
    return auth ? auth.apply(response) : response;
  } catch (error) {
    const response = tooLarge ? failure(413, "request_too_large", "The upload is too large.") :
      error instanceof Error && ["TimeoutError", "AbortError"].includes(error.name) ? failure(504, "upstream_timeout", "This operation took too long. Please try again.") :
        failure(503, "service_unavailable", "This service is temporarily unavailable. Please try again.");
    return auth ? auth.apply(response) : response;
  }
}
