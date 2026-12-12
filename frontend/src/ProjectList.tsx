import { FormEvent, useEffect, useState } from "react";
import { api, Project } from "./api";

export default function ProjectList({ onOpen }: { onOpen: (p: Project) => void }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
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
          <li key={p.id}>
            <button type="button" className="link" onClick={() => onOpen(p)}>
              {p.name}
            </button>
          </li>
        ))}
      </ul>
      {projects.length === 0 && !error && <p>No projects yet.</p>}
    </main>
  );
}
