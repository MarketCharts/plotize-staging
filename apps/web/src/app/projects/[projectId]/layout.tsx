import { WorkflowStepper } from "@/components/WorkflowStepper";
import {getServerProject} from "@/lib/api/server";
import {ApiRequestError} from "@/lib/api/projects";
import {redirect} from "next/navigation";
import type { ReactNode } from "react";

export default async function ProjectLayout({ children, params }: {
  children: ReactNode;
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  try {
    const result = await getServerProject(projectId);
    return <WorkflowStepper projectId={projectId} project={result.project} revision={result.revision}>{children}</WorkflowStepper>;
  } catch (error) {
    if (error instanceof ApiRequestError && error.status === 401) {
      redirect(`/login?next=${encodeURIComponent(`/projects/${projectId}`)}`);
    }
    return children;
  }
}
