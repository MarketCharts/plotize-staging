"use client";

export default function ProjectError({ reset }: Readonly<{ reset: () => void }>) {
  return (
    <section className="page-shell error-state">
      <h1>Project unavailable</h1>
      <p>Plotize could not load this project from the API.</p>
      <button type="button" onClick={reset}>
        Try again
      </button>
    </section>
  );
}
