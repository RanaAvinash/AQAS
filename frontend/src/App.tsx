import { useEffect, useState } from "react";
import { api, DEFAULT_CODER, getCoder, Health, Project, setCoder } from "./api";
import ProjectList from "./ProjectList";
import ProjectView, { Section } from "./ProjectView";

const SECTIONS = [
  "Files",
  "Codes",
  "Cases",
  "Memos",
  "Sets",
  "Queries",
  "Charts",
  "Reports",
] as const;
const READY: ReadonlySet<string> = new Set(SECTIONS);

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [section, setSection] = useState<Section>("Files");
  const [searchDraft, setSearchDraft] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [coder, setCoderName] = useState(() => (getCoder() === DEFAULT_CODER ? "" : getCoder()));

  useEffect(() => {
    api
      .health()
      .then(setHealth)
      .catch(() => setHealth(null));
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
        {project && (
          <form
            className="search"
            role="search"
            onSubmit={(e) => {
              e.preventDefault();
              if (!searchDraft.trim()) return;
              setSearchQuery(searchDraft.trim());
              setSection("Search");
            }}
          >
            <input
              type="search"
              aria-label="Search project"
              placeholder="Search this project"
              value={searchDraft}
              onChange={(e) => setSearchDraft(e.target.value)}
            />
          </form>
        )}
        {project && (
          <label
            className="coder"
            title="Coding you add is recorded under this name, so two people's coding can be compared"
          >
            Coding as
            <input
              aria-label="Coding as"
              placeholder="you"
              maxLength={32}
              value={coder}
              onChange={(e) => {
                setCoderName(e.target.value);
                setCoder(e.target.value);
              }}
            />
          </label>
        )}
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
            title={READY.has(s) ? undefined : "Coming soon"}
            onClick={() => setSection(s as Section)}
          >
            {s}
          </button>
        ))}
      </nav>
      {project ? (
        <ProjectView
          key={project.id}
          project={project}
          section={section}
          onSection={setSection}
          searchQuery={searchQuery}
        />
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
