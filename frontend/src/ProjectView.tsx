import { useCallback, useEffect, useState } from "react";
import { Code, codesApi, Project } from "./api";
import CasesView from "./CasesView";
import CodesView from "./CodesView";
import FilesView from "./FilesView";

export type Section = "Files" | "Codes" | "Cases";

export default function ProjectView({
  project,
  section,
  onSection,
}: {
  project: Project;
  section: Section;
  onSection: (s: Section) => void;
}) {
  const [codes, setCodes] = useState<Code[]>([]);
  const [openDocumentId, setOpenDocumentId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refreshCodes = useCallback(() => {
    codesApi
      .list(project.id)
      .then(setCodes)
      .catch((e: Error) => setError(e.message));
  }, [project.id]);

  useEffect(refreshCodes, [refreshCodes]);

  return (
    <main className="content">
      {error && <p className="error">{error}</p>}
      {section === "Files" ? (
        <FilesView
          projectId={project.id}
          codes={codes}
          onCodesChanged={refreshCodes}
          openDocumentId={openDocumentId}
        />
      ) : section === "Cases" ? (
        <CasesView projectId={project.id} />
      ) : (
        <CodesView
          projectId={project.id}
          codes={codes}
          onChanged={refreshCodes}
          onOpenDocument={(id) => {
            setOpenDocumentId(id);
            onSection("Files");
          }}
        />
      )}
    </main>
  );
}
