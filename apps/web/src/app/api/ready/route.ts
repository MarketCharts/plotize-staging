import {apiBaseUrl} from "@/lib/api/config";
import {authConfig, hostedMode} from "@/lib/auth/config";
import {stagingEnabled, validateStagingUsers} from "@/lib/auth/staging";

export const dynamic = "force-dynamic";

export async function GET() {
  let ready = false;
  try {
    if (hostedMode()) authConfig();
    if (stagingEnabled()) validateStagingUsers();
    const response = await fetch(`${apiBaseUrl()}/v1/ready`, {
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5000),
    });
    ready = response.status === 204;
  } catch { /* No upstream details in a public readiness response. */ }
  return new Response(null, {status: ready ? 204 : 503, headers: {"Cache-Control": "no-store"}});
}
