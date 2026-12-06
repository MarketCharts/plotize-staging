import {AuthForm} from "@/components/AuthForm";
import {safeDestination} from "@/lib/auth/config";
import {stagingEnabled} from "@/lib/auth/staging";
import Link from "next/link";

export const dynamic = "force-dynamic";

export default async function Signup({searchParams}: {searchParams: Promise<{next?: string}>}) {
  if (stagingEnabled()) return <section className="auth-page">
    <h1>Staging is invite-only</h1><p>Sign in with an approved test account.</p>
    <Link href="/login">Sign in</Link>
  </section>;
  return <AuthForm action="signup" next={safeDestination((await searchParams).next)} />;
}
