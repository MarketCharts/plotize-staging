import {NextRequest, NextResponse} from "next/server";
import {allowedOrigin, hostedMode, safeDestination} from "@/lib/auth/config";
import {stagingEnabled} from "@/lib/auth/staging";

export async function proxy(request: NextRequest) {
  try {
    if (!hostedMode()) return NextResponse.next();
    const {requestAuth} = await import("@/lib/auth/server");
    const auth = requestAuth(request);
    const session = await auth.verifiedSession();
    if (!session) {
      const joining = !stagingEnabled() && request.nextUrl.pathname === "/start" && request.nextUrl.searchParams.get("join") === "1";
      const login = new URL(joining ? "/signup" : "/login", allowedOrigin(request));
      login.searchParams.set("next", joining ? "/start" : safeDestination(request.nextUrl.pathname + request.nextUrl.search));
      return auth.apply(NextResponse.redirect(login));
    }
    return auth.apply(NextResponse.next({request}));
  } catch {
    return new NextResponse("Sign-in is temporarily unavailable. Please try again.", {status: 503, headers: {"Cache-Control": "private, no-store"}});
  }
}

export const config = {matcher: ["/import/:path*", "/projects/:path*", "/account/:path*", "/dashboard/:path*", "/start"]};
