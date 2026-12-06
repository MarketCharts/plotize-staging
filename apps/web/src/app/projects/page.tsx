import Link from "next/link";
import {ProjectsList} from "../../components/ProjectsList";
export const metadata = {title: "Projects | Plotize"};

export default function ProjectsPage() {
  return (
    <section className="page-shell commercial-workspace">
      <div className="commercial-header"><div><p className="eyebrow">Workspace</p><h1>Your projects</h1></div>
        <Link className="command-link" href="/import">Start a new project</Link></div>
      <ProjectsList />
    </section>
  );
}
