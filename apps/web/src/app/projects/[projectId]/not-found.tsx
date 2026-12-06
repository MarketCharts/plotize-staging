import Link from "next/link";

export default function ProjectNotFound() {
  return (
    <section className="page-shell error-state">
      <h1>Project not found</h1>
      <p>This project could not be found. Return to Projects and choose another one.</p>
      <Link className="text-link" href="/projects">
        Project workspace
      </Link>
    </section>
  );
}
