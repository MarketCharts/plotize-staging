"use client";

import Link from "next/link";
import {useCallback, useEffect, useState} from "react";
import {apiClient} from "../lib/api/client";
import type {components} from "../lib/api/schema";
import {listSavedProjects} from "../lib/api/projects";

type Project = components["schemas"]["ProjectSummaryResponse"];

const pageSize = 12;

export function ProjectsList({recent = false}: {recent?: boolean}) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("recent");
  const [page, setPage] = useState(0);
  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setProjects(await listSavedProjects());
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Your projects could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {void reload();}, [reload]);

  async function remove(project: Project) {
    if (!window.confirm(`Delete "${project.title}" and its saved revisions? This cannot be undone.`)) return;
    setDeleting(project.project_id);
    setError("");
    try {
      const response = await apiClient.DELETE("/v1/projects/{project_id}", {
        params: {path: {project_id: project.project_id}, query: {expected_revision: project.revision}},
      });
      if (response.response.status === 409) throw new Error("This project changed. Refresh the list before deleting it.");
      if (response.error) throw new Error("This project could not be deleted. Please try again.");
      setProjects((current) => current.filter((item) => item.project_id !== project.project_id));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "This project could not be deleted.");
    } finally {
      setDeleting(null);
    }
  }

  const filtered = projects.filter(project => project.title.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase())).sort(
    (a, b) => (sort === "name" ? a.title.localeCompare(b.title) : b.updated_at.localeCompare(a.updated_at))
      || a.project_id.localeCompare(b.project_id),
  );
  const maxPage = Math.max(0, Math.ceil(filtered.length / pageSize) - 1);
  const current = Math.min(page, maxPage);
  const shown = recent ? filtered.slice(0, 5) : filtered.slice(current * pageSize, (current + 1) * pageSize);
  return <div aria-busy={loading}>
    {error && <p role="alert">{error}</p>}
    {loading ? <p role="status">Loading your projects...</p> : <>
      {!recent && projects.length > 0 && <div className="projects-toolbar">
        <label className="field">Search projects<input type="search" value={search}
          onChange={event => {setSearch(event.target.value); setPage(0);}} /></label>
        <label className="field">Sort<select value={sort} onChange={event => {setSort(event.target.value); setPage(0);}}>
          <option value="recent">Last modified</option><option value="name">Name (A–Z)</option></select></label>
      </div>}
      {projects.length === 0 && !error ? <div className="commercial-empty">
        <h3>No saved projects yet</h3><p>Bring your own data, or start with a small example.</p>
        <Link href="/import?example=wind" className="secondary-action">Try example data</Link>
      </div> : shown.length === 0 && !error ? <p>No projects match your search.</p> : <ul className="saved-project-list">
        {shown.map((project) => <li key={project.project_id}>
          <div><Link href={`/projects/${encodeURIComponent(project.project_id)}/chart`}>{project.title}</Link>
            <p>Updated <time dateTime={project.updated_at}>{new Date(project.updated_at).toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"})}</time> · Revision {project.revision}</p>
          </div>
          {!recent && <button className="secondary-action" type="button" disabled={deleting !== null} onClick={() => void remove(project)}>
            {deleting === project.project_id ? "Deleting..." : "Delete"}</button>}
        </li>)}
      </ul>}
      {!recent && maxPage > 0 && <nav className="projects-pagination" aria-label="Project pages">
        <button className="secondary-action" disabled={current === 0} onClick={() => setPage(current - 1)}>Previous</button>
        <span>Page {current + 1} of {maxPage + 1}</span>
        <button className="secondary-action" disabled={current === maxPage} onClick={() => setPage(current + 1)}>Next</button>
      </nav>}
      {(!recent || error) && <button type="button" className="text-action" onClick={() => void reload()}>Refresh projects</button>}
    </>}
  </div>;
}
