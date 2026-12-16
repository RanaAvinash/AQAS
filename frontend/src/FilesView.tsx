import { ChangeEvent, useEffect, useRef, useState } from "react";
import {
  api,
  Code,
  DocumentFull,
  DocumentSummary,
  ImportFailure,
  LinkType,
  SUPPORTED_FILE_TYPES,
} from "./api";
import DocumentViewer from "./DocumentViewer";
import SurveyImport from "./SurveyImport";

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export default function FilesView({
  projectId,
  codes,
  onCodesChanged,
  openDocumentId,
  onOpenMemo,
}: {
  projectId: number;
  codes: Code[];
  onCodesChanged: () => void;
  openDocumentId?: number | null;
  onOpenMemo: (type: LinkType, id: number, name: string) => void;
}) {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [open, setOpen] = useState<DocumentFull | null>(null);
  const [failures, setFailures] = useState<ImportFailure[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let current = true;
    api
      .listDocuments(projectId)
      .then((list) => current && setDocs(list))
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [projectId]);

  useEffect(() => {
    if (openDocumentId) onOpen(openDocumentId);
  }, [openDocumentId]);

  async function onFiles(e: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.target.files ?? []);
    if (files.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.importDocuments(projectId, files);
      setFailures(result.failed);
      // Re-read the list so a slower earlier load can't overwrite new imports.
      setDocs(await api.listDocuments(projectId));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  async function onOpen(id: number) {
    try {
      setOpen(await api.getDocument(id));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function onDelete(doc: DocumentSummary) {
    if (!window.confirm(`Delete "${doc.name}" from this project?`)) return;
    try {
      await api.deleteDocument(doc.id);
      setDocs((prev) => prev.filter((d) => d.id !== doc.id));
      if (open?.id === doc.id) setOpen(null);
      onCodesChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="files">
      <section className="file-list" aria-label="Files">
        <div className="file-list-header">
          <h2>Files</h2>
          <label className="button">
            {busy ? "Importing…" : "Import files"}
            <input
              ref={input}
              type="file"
              multiple
              accept={SUPPORTED_FILE_TYPES}
              onChange={onFiles}
              disabled={busy}
              hidden
              data-testid="file-input"
            />
          </label>
        </div>
        <p className="hint">
          TXT, Word (.docx) and PDF files with selectable text, and audio or video recordings.
        </p>
        <SurveyImport
          projectId={projectId}
          onImported={() =>
            api
              .listDocuments(projectId)
              .then(setDocs)
              .catch((e: Error) => setError(e.message))
          }
        />
        {error && <p className="error">{error}</p>}
        {failures.length > 0 && (
          <ul className="error" aria-label="Import errors">
            {failures.map((f) => (
              <li key={f.name}>
                {f.name}: {f.error}
              </li>
            ))}
          </ul>
        )}
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th>Size</th>
              <th aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.id} className={open?.id === d.id ? "selected" : undefined}>
                <td>
                  <button type="button" className="link" onClick={() => onOpen(d.id)}>
                    {d.name}
                  </button>
                </td>
                <td>{d.kind.toUpperCase()}</td>
                <td>{formatSize(d.size_bytes)}</td>
                <td>
                  <button type="button" aria-label={`Delete ${d.name}`} onClick={() => onDelete(d)}>
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {docs.length === 0 && <p>No files yet. Import interviews, notes or articles to start.</p>}
      </section>
      {open && (
        <DocumentViewer
          doc={open}
          codes={codes}
          onCodesChanged={onCodesChanged}
          onOpenMemo={() => onOpenMemo("document", open.id, open.name)}
          documents={docs}
          onOpenDocument={onOpen}
          onDocumentChanged={() => onOpen(open.id)}
        />
      )}
    </div>
  );
}
