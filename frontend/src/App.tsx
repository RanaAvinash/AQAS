import { useEffect, useState } from "react";
import { api, Health, Project } from "./api";
import ProjectList from "./ProjectList";
import ProjectView, { Section } from "./ProjectView";

const SECTIONS = ["Files", "Codes", "Cases", "Memos", "Queries"] as const;
const READY: ReadonlySet<string> = new Set(["Files", "Codes", "Cases", "Memos"]);

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [section, setSection] = useState<Section>("Files");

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
            aria-current={project && s === section ? "page" : undefined}
            title={READY.has(s) ? undefined : "Coming in Phase 1"}
            onClick={() => setSection(s as Section)}
          >
            {s}
          </button>
        ))}
      </nav>
      {project ? (
        <ProjectView project={project} section={section} onSection={setSection} />
      ) : (
        <ProjectList
          onOpen={(p) => {
            setProject(p);
            setSection("Files");
          }}
        />
      )}
    </div>
  );
}
