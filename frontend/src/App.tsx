import { FormEvent, useEffect, useState } from "react";
import { api, Health, Project } from "./api";

const SECTIONS = ["Files", "Codes", "Cases", "Memos", "Queries"] as const;

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
    api.listProjects().then(setProjects).catch((e: Error) => setError(e.message));
  }, []);

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      const project = await api.createProject(name.trim());
      setProjects((prev) => [project, ...prev]);
      setName("");
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="shell">
      <header className="topbar">
        <strong>AQAS</strong>
        <span className="status" role="status">
          {health ? `API ${health.status} · v${health.version}` : "API offline"}
          {health && (health.ai_available ? " · AI on" : " · AI off")}
        </span>
      </header>
      <nav className="sidebar" aria-label="Project sections">
        {SECTIONS.map((s) => (
          <button key={s} type="button" disabled title="Coming in Phase 1">
            {s}
          </button>
        ))}
      </nav>
      <main className="content">
        <h1>Projects</h1>
        <form onSubmit={onCreate}>
          <label htmlFor="project-name">New project</label>
          <input
            id="project-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Nurse interviews 2026"
          />
          <button type="submit">Create</button>
        </form>
        {error && <p className="error">{error}</p>}
        <ul className="projects">
          {projects.map((p) => (
            <li key={p.id}>{p.name}</li>
          ))}
        </ul>
        {projects.length === 0 && !error && <p>No projects yet.</p>}
      </main>
    </div>
  );
}
