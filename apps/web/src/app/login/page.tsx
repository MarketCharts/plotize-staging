import {AuthForm} from "@/components/AuthForm";
import {safeDestination} from "@/lib/auth/config";
import {stagingEnabled} from "@/lib/auth/staging";

export const dynamic = "force-dynamic";
export default async function Login({searchParams}: {searchParams: Promise<{next?: string; notice?: string}>}) {
  const query = await searchParams;
  return <AuthForm action="login" next={safeDestination(query.next)} notice={query.notice} inviteOnly={stagingEnabled()} />;
}
