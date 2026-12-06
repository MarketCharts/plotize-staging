import {redirect} from "next/navigation";

type LegacyTextPageProps = Readonly<{params: Promise<{projectId: string}>}>;

export default async function LegacyTextPage({params}: LegacyTextPageProps) {
  const {projectId} = await params;
  redirect(`/projects/${projectId}/highlights`);
}
