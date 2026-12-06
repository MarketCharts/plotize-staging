import Link from "next/link";
import {ProjectsList} from "@/components/ProjectsList";
import {DashboardUsage} from "@/components/DashboardUsage";
import {hostedMode} from "@/lib/auth/config";

export const metadata = {title: "Dashboard | Plotize"};

export default function Dashboard() {
  return <section className="page-shell commercial-workspace">
    <div className="commercial-header"><div><p className="eyebrow">Workspace</p><h1>Welcome to Plotize</h1></div>
      <Link href="/start" className="command-link">Create new project</Link></div>
    {hostedMode() && <DashboardUsage />}
    <section className="commercial-section" aria-labelledby="recent-projects">
      <div className="commercial-header"><h2 id="recent-projects">Recent projects</h2><Link href="/projects" className="text-link">View all projects</Link></div>
      <ProjectsList recent />
    </section>
  </section>;
}
