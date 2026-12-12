import { useCallback, useEffect, useState } from "react";
import { Code, codesApi, LinkType, memosApi, Project } from "./api";
import CasesView from "./CasesView";
import CodesView from "./CodesView";
import FilesView from "./FilesView";
import MemosView from "./MemosView";

export type Section = "Files" | "Codes" | "Cases" | "Memos";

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

  const [openMemoId, setOpenMemoId] = useState<number | null>(null);
  const openLinkedMemo = useCallback(
    async (type: LinkType, id: number, name: string) => {
      try {
        const memo = await memosApi.openLinked(project.id, type, id, name);
        setOpenMemoId(memo.id);
        onSection("Memos");
      } catch (err) {
        setError((err as Error).message);
      }
    },
    [project.id, onSection],
  );

  return (
    <main className="content">
      {error && <p className="error">{error}</p>}
      {section === "Files" && (
        <FilesView
          projectId={project.id}
          codes={codes}
          onCodesChanged={refreshCodes}
          openDocumentId={openDocumentId}
          onOpenMemo={openLinkedMemo}
        />
      )}
      {section === "Codes" && (
        <CodesView
          projectId={project.id}
          codes={codes}
          onChanged={refreshCodes}
          onOpenDocument={(id) => {
            setOpenDocumentId(id);
            onSection("Files");
          }}
          onOpenMemo={openLinkedMemo}
        />
      )}
      {section === "Cases" && <CasesView projectId={project.id} onOpenMemo={openLinkedMemo} />}
      {section === "Memos" && <MemosView projectId={project.id} openMemoId={openMemoId} />}
    </main>
  );
}
