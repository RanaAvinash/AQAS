import { FormEvent, useEffect, useState } from "react";
import { api, Project, QdpxImport } from "./api";

export default function ProjectList({ onOpen }: { onOpen: (p: Project) => void }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const [imported, setImported] = useState<QdpxImport | null>(null);

  useEffect(() => {
    api
      .listProjects()
      .then(setProjects)
      .catch((e: Error) => setError(e.message));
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

  async function onImport(file: File | undefined) {
    if (!file) return;
    setImporting(true);
    setError(null);
    setImported(null);
    try {
      const result = await api.importQdpx(file);
      setProjects((prev) => [result.project, ...prev]);
      setImported(result);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setImporting(false);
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
      <div className="qdpx-import">
        <label className="button">
          {importing ? "Importing…" : "Import a QDPX project"}
          <input
            type="file"
            accept=".qdpx,.qde"
            hidden
            disabled={importing}
            aria-label="Import a QDPX project"
            onChange={(e) => {
              onImport(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </label>
        <span className="hint">
          REFI-QDA files exported from other qualitative analysis software.
        </span>
      </div>
      {imported && (
        <div className="notice" role="status">
          <p>
            Imported “{imported.project.name}”:{" "}
            {Object.entries(imported.counts)
              .map(([what, n]) => `${n} ${n === 1 ? what.replace(/s$/, "") : what}`)
              .join(", ") || "an empty project"}
            .{" "}
            <button type="button" className="link" onClick={() => onOpen(imported.project)}>
              Open it
            </button>
          </p>
          {imported.warnings.length > 0 && (
            <ul>
              {imported.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          )}
        </div>
      )}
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
