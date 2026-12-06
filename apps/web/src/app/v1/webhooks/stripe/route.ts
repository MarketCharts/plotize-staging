import {apiBaseUrl} from "@/lib/api/config";
import {hostedMode} from "@/lib/auth/config";

export const runtime = "nodejs";

// Keep in sync with MAX_WEBHOOK in FastAPI. No JSON decode or reserialization.
const maximum = 256 * 1024;
const headers = {"Cache-Control": "no-store"};

export function OPTIONS() {
  return new Response(null, {status: 405, headers: {...headers, Allow: "POST"}});
}

export async function POST(request: Request) {
  try {
    if (!hostedMode() || process.env.PLOTIZE_STRIPE_WEBHOOK_INGRESS !== "true") {
      return new Response(null, {status: 404, headers});
    }
    const signature = request.headers.get("stripe-signature");
    const contentType = request.headers.get("content-type");
    const encoding = request.headers.get("content-encoding");
    if (!signature || signature.length > 4096 ||
        contentType?.split(";")[0]?.trim().toLowerCase() !== "application/json" ||
        (encoding && encoding !== "identity") || new URL(request.url).search) {
      return new Response(null, {status: 400, headers});
    }
    const declared = request.headers.get("content-length");
    if (declared !== null && (!/^\d+$/.test(declared) || Number(declared) > maximum)) {
      return new Response(null, {status: 413, headers});
    }
    const reader = request.body?.getReader();
    if (!reader) return new Response(null, {status: 400, headers});
    const deadline = AbortSignal.any([request.signal, AbortSignal.timeout(10_000)]);
    const stop = () => {void reader.cancel().catch(() => undefined);};
    deadline.addEventListener("abort", stop, {once: true});
    const parts: Uint8Array[] = [];
    let length = 0;
    try {
      while (!deadline.aborted) {
        const {done, value} = await reader.read();
        if (done) break;
        length += value.byteLength;
        if (length > maximum) {
          stop();
          return new Response(null, {status: 413, headers});
        }
        parts.push(value);
      }
    } finally {deadline.removeEventListener("abort", stop);}
    deadline.throwIfAborted();
    const upstream = await fetch(`${apiBaseUrl()}/v1/webhooks/stripe`, {
      method: "POST",
      headers: {"Content-Type": contentType!, "Stripe-Signature": signature},
      body: Buffer.concat(parts, length),
      redirect: "error", cache: "no-store", signal: deadline,
    });
    // The backend verifies the signature and commits the inbox before 2xx.
    // Stripe needs only the status; never relay internal response content.
    void upstream.body?.cancel().catch(() => undefined);
    const id = upstream.headers.get("x-request-id");
    return new Response(null, {
      status: upstream.status,
      headers: id ? {...headers, "X-Request-ID": id} : headers,
    });
  } catch {
    return new Response(null, {status: 503, headers});
  }
}
