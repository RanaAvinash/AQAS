import { useEffect, useState } from "react";
import { api, Health, Project } from "./api";
import FilesView from "./FilesView";
import ProjectList from "./ProjectList";

const SECTIONS = ["Files", "Codes", "Cases", "Memos", "Queries"] as const;
const READY: ReadonlySet<string> = new Set(["Files"]);

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [project, setProject] = useState<Project | null>(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
  }, []);

  return (
    <div className="shell">
      <header className="topbar">
        <span>
          <button type="button" className="brand" onClick={() => setProject(null)}>
            AQAS
          </button>
          {project && <span className="crumb"> / {project.name}</span>}
        </span>
        <span className="status" role="status">
          {health ? `API ${health.status} · v${health.version}` : "API offline"}
          {health && (health.ai_available ? " · AI on" : " · AI off")}
        </span>
      </header>
      <nav className="sidebar" aria-label="Project sections">
        {SECTIONS.map((s) => (
          <button
            key={s}
            type="button"
            disabled={!project || !READY.has(s)}
            aria-current={project && s === "Files" ? "page" : undefined}
            title={READY.has(s) ? undefined : "Coming in Phase 1"}
          >
            {s}
          </button>
        ))}
      </nav>
      {project ? (
        <main className="content">
          <FilesView projectId={project.id} />
        </main>
      ) : (
        <ProjectList onOpen={setProject} />
      )}
    </div>
  );
}
