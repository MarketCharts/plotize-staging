import { redirect } from "next/navigation";

type ProjectPageProps = Readonly<{ params: Promise<{ projectId: string }> }>;

export default async function ProjectPage({ params }: ProjectPageProps) {
  const { projectId } = await params;
  redirect(`/projects/${projectId}/chart`);
}
