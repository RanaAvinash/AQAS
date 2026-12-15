import { useCallback, useEffect, useState } from "react";
import { Code, codesApi, LinkType, memosApi, Project } from "./api";
import CasesView from "./CasesView";
import ChartsView from "./ChartsView";
import CodesView from "./CodesView";
import FilesView from "./FilesView";
import MemosView from "./MemosView";
import QueriesView from "./QueriesView";
import ReportsView from "./ReportsView";
import SearchView, { SearchTarget } from "./SearchView";
import SetsView from "./SetsView";

export type Section =
  | "Files"
  | "Codes"
  | "Cases"
  | "Memos"
  | "Sets"
  | "Queries"
  | "Charts"
  | "Reports"
  | "Search";

export default function ProjectView({
  project,
  section,
  onSection,
  searchQuery = "",
}: {
  project: Project;
  section: Section;
  onSection: (s: Section) => void;
  searchQuery?: string;
}) {
  const [openCodeId, setOpenCodeId] = useState<number | null>(null);
  const [openCaseId, setOpenCaseId] = useState<number | null>(null);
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

  const openSearchTarget = (t: SearchTarget) => {
    if (t.type === "document") {
      setOpenDocumentId(t.id);
      onSection("Files");
    } else if (t.type === "code") {
      setOpenCodeId(t.id);
      onSection("Codes");
    } else if (t.type === "case") {
      setOpenCaseId(t.id);
      onSection("Cases");
    } else {
      setOpenMemoId(t.id);
      onSection("Memos");
    }
  };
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
          openCodeId={openCodeId}
        />
      )}
      {section === "Cases" && (
        <CasesView projectId={project.id} onOpenMemo={openLinkedMemo} openCaseId={openCaseId} />
      )}
      {section === "Sets" && <SetsView projectId={project.id} />}
      {section === "Reports" && <ReportsView projectId={project.id} codes={codes} />}
      {section === "Charts" && (
        <ChartsView
          projectId={project.id}
          codes={codes}
          onOpenDocument={(id) => {
            setOpenDocumentId(id);
            onSection("Files");
          }}
        />
      )}
      {section === "Queries" && (
        <QueriesView
          projectId={project.id}
          codes={codes}
          onCodesChanged={refreshCodes}
          onOpenDocument={(id) => {
            setOpenDocumentId(id);
            onSection("Files");
          }}
        />
      )}
      {section === "Search" && searchQuery && (
        <SearchView projectId={project.id} query={searchQuery} onOpen={openSearchTarget} />
      )}
      {section === "Memos" && <MemosView projectId={project.id} openMemoId={openMemoId} />}
    </main>
  );
}
