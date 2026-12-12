import { ChangeEvent, FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  api,
  AttributeType,
  Case,
  caseCodingApi,
  casesApi,
  Classification,
  DocumentSummary,
  LinkType,
} from "./api";

const ALL = "all";

function ValueCell({
  value,
  type,
  label,
  onSave,
}: {
  value: string;
  type: AttributeType;
  label: string;
  onSave: (v: string) => Promise<boolean>;
}) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  const save = async () => {
    if (draft !== value && !(await onSave(draft))) setDraft(value);
  };
  return (
    <input
      className="cell"
      aria-label={label}
      type={type === "date" ? "date" : "text"}
      inputMode={type === "number" ? "decimal" : undefined}
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={save}
      onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
    />
  );
}

export default function CasesView({
  projectId,
  onOpenMemo,
  openCaseId,
}: {
  openCaseId?: number | null;
  projectId: number;
  onOpenMemo: (type: LinkType, id: number, name: string) => void;
}) {
  const [classifications, setClassifications] = useState<Classification[]>([]);
  const [cases, setCases] = useState<Case[]>([]);
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [filter, setFilter] = useState<string>(ALL);
  const [selectedId, setSelectedId] = useState<number | null>(openCaseId ?? null);
  const [newCase, setNewCase] = useState("");
  const [newClassification, setNewClassification] = useState("");
  const [newAttr, setNewAttr] = useState("");
  const [newAttrType, setNewAttrType] = useState<AttributeType>("text");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const [cl, cs, ds] = await Promise.all([
      casesApi.classifications(projectId),
      casesApi.list(projectId),
      api.listDocuments(projectId),
    ]);
    setClassifications(cl);
    setCases(cs);
    setDocs(ds);
  }, [projectId]);

  useEffect(() => {
    refresh().catch((e: Error) => setError(e.message));
  }, [refresh]);

  const active = classifications.find((c) => String(c.id) === filter) ?? null;
  const shown = useMemo(
    () => (active ? cases.filter((c) => c.classification_id === active.id) : cases),
    [cases, active],
  );
  const selected = cases.find((c) => c.id === selectedId) ?? null;
  const [passages, setPassages] = useState<{ id: number; document_name: string; text: string }[]>(
    [],
  );
  useEffect(() => {
    if (!selected || selected.passage_count === 0) return setPassages([]);
    caseCodingApi
      .passages(selected.id)
      .then(setPassages)
      .catch(() => setPassages([]));
  }, [selected?.id, selected?.passage_count]);
  const classificationName = (id: number | null) =>
    classifications.find((c) => c.id === id)?.name ?? "Unclassified";
  const unlinkedDocs = docs.filter((d) => !cases.some((c) => c.document_ids.includes(d.id)));

  async function run(action: () => Promise<unknown>, message?: string): Promise<boolean> {
    try {
      await action();
      await refresh();
      setError(null);
      setNotice(message ?? null);
      return true;
    } catch (err) {
      setError((err as Error).message);
      return false;
    }
  }

  function onAddCase(e: FormEvent) {
    e.preventDefault();
    const name = newCase.trim();
    if (!name) return;
    run(async () => {
      const c = await casesApi.create(projectId, name, active?.id ?? null);
      setNewCase("");
      setSelectedId(c.id);
    });
  }

  function onAddClassification(e: FormEvent) {
    e.preventDefault();
    const name = newClassification.trim();
    if (!name) return;
    run(async () => {
      const c = await casesApi.createClassification(projectId, name);
      setNewClassification("");
      setFilter(String(c.id));
    });
  }

  function onAddAttribute(e: FormEvent) {
    e.preventDefault();
    const name = newAttr.trim();
    if (!name || !active) return;
    run(async () => {
      await casesApi.createAttribute(active.id, name, newAttrType);
      setNewAttr("");
    });
  }

  function onImport(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const name = active?.name ?? window.prompt("Classification for these cases", "Participant");
    if (!name) return;
    let summary = "";
    run(async () => {
      const r = await casesApi.importSheet(projectId, file, name);
      setFilter(String(r.classification.id));
      summary =
        `Imported ${r.cases_created} new and ${r.cases_updated} existing cases.` +
        (r.errors.length ? ` Skipped: ${r.errors.join("; ")}` : "");
    }).then((ok) => ok && setNotice(summary));
  }

  return (
    <div className="cases">
      <section aria-label="Cases">
        <div className="toolbar">
          <h2>Cases</h2>
          <select
            aria-label="Classification"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value={ALL}>All cases</option>
            {classifications.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} ({c.case_count})
              </option>
            ))}
          </select>
          <label className="button">
            Import spreadsheet
            <input
              type="file"
              accept=".csv,.xlsx"
              hidden
              onChange={onImport}
              data-testid="sheet-input"
            />
          </label>
          <button
            type="button"
            disabled={unlinkedDocs.length === 0}
            title="One case per file that isn't in a case yet"
            onClick={() =>
              run(
                () =>
                  casesApi.fromDocuments(
                    projectId,
                    unlinkedDocs.map((d) => d.id),
                    active?.id ?? null,
                  ),
                `Created cases for ${unlinkedDocs.length} files.`,
              )
            }
          >
            Create cases from files ({unlinkedDocs.length})
          </button>
        </div>

        <div className="toolbar">
          <form onSubmit={onAddCase}>
            <input
              aria-label="New case"
              placeholder="New case name"
              value={newCase}
              onChange={(e) => setNewCase(e.target.value)}
            />
            <button type="submit">Add case</button>
          </form>
          {active ? (
            <form onSubmit={onAddAttribute}>
              <input
                aria-label="New attribute"
                placeholder="New attribute"
                value={newAttr}
                onChange={(e) => setNewAttr(e.target.value)}
              />
              <select
                aria-label="Attribute type"
                value={newAttrType}
                onChange={(e) => setNewAttrType(e.target.value as AttributeType)}
              >
                <option value="text">Text</option>
                <option value="number">Number</option>
                <option value="date">Date</option>
              </select>
              <button type="submit">Add attribute</button>
            </form>
          ) : (
            <form onSubmit={onAddClassification}>
              <input
                aria-label="New classification"
                placeholder="New classification, e.g. Participant"
                value={newClassification}
                onChange={(e) => setNewClassification(e.target.value)}
              />
              <button type="submit">Add classification</button>
            </form>
          )}
        </div>

        {notice && <p className="notice">{notice}</p>}
        {error && <p className="error">{error}</p>}

        <div className="table-scroll">
          <table className="case-table">
            <thead>
              <tr>
                <th>Case</th>
                {active ? (
                  active.attributes.map((a) => (
                    <th key={a.id} title={`${a.type} attribute`}>
                      {a.name}
                      <button
                        type="button"
                        className="icon"
                        aria-label={`Delete attribute ${a.name}`}
                        onClick={() =>
                          window.confirm(`Delete attribute "${a.name}" and all its values?`) &&
                          run(() => casesApi.deleteAttribute(a.id))
                        }
                      >
                        ×
                      </button>
                    </th>
                  ))
                ) : (
                  <th>Classification</th>
                )}
                <th>Files</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((c) => (
                <tr key={c.id} className={c.id === selectedId ? "selected" : undefined}>
                  <td>
                    <button type="button" className="link" onClick={() => setSelectedId(c.id)}>
                      {c.name}
                    </button>
                  </td>
                  {active ? (
                    active.attributes.map((a) => (
                      <td key={a.id}>
                        <ValueCell
                          value={c.values[a.id] ?? ""}
                          type={a.type}
                          label={`${a.name} for ${c.name}`}
                          onSave={(v) => run(() => casesApi.setValues(c.id, { [a.id]: v }))}
                        />
                      </td>
                    ))
                  ) : (
                    <td>{classificationName(c.classification_id)}</td>
                  )}
                  <td>{c.document_ids.length}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {shown.length === 0 && (
          <p>No cases yet. Add one, import a spreadsheet, or create them from files.</p>
        )}
        {active && (
          <button
            type="button"
            className="danger"
            onClick={() =>
              window.confirm(
                `Delete classification "${active.name}"? Its cases stay but lose their attribute values.`,
              ) &&
              run(async () => {
                await casesApi.deleteClassification(active.id);
                setFilter(ALL);
              })
            }
          >
            Delete classification
          </button>
        )}
      </section>

      {selected && (
        <section className="case-detail" aria-label={`Case ${selected.name}`}>
          <h3>{selected.name}</h3>
          <label>
            Classification{" "}
            <select
              aria-label="Case classification"
              value={selected.classification_id ?? ""}
              onChange={(e) =>
                run(() =>
                  casesApi.update(
                    selected.id,
                    e.target.value
                      ? { classification_id: Number(e.target.value) }
                      : { unclassify: true },
                  ),
                )
              }
            >
              <option value="">Unclassified</option>
              {classifications.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
          <h4>Files</h4>
          <ul className="file-checks">
            {docs.map((d) => (
              <li key={d.id}>
                <label>
                  <input
                    type="checkbox"
                    checked={selected.document_ids.includes(d.id)}
                    onChange={(e) =>
                      run(() =>
                        casesApi.setDocuments(
                          selected.id,
                          e.target.checked
                            ? [...selected.document_ids, d.id]
                            : selected.document_ids.filter((id) => id !== d.id),
                        ),
                      )
                    }
                  />
                  {d.name}
                </label>
              </li>
            ))}
          </ul>
          {docs.length === 0 && <p>No files in this project yet.</p>}
          {passages.length > 0 && (
            <>
              <h4>Coded passages ({passages.length})</h4>
              <ol className="references">
                {passages.map((p) => (
                  <li key={p.id}>
                    <span className="hint">{p.document_name}</span>
                    <blockquote>{p.text}</blockquote>
                  </li>
                ))}
              </ol>
            </>
          )}
          <button type="button" onClick={() => onOpenMemo("case", selected.id, selected.name)}>
            Case memo
          </button>{" "}
          <button
            type="button"
            className="danger"
            onClick={() =>
              window.confirm(`Delete case "${selected.name}"? Its files stay in the project.`) &&
              run(async () => {
                await casesApi.remove(selected.id);
                setSelectedId(null);
              })
            }
          >
            Delete case
          </button>
        </section>
      )}
    </div>
  );
}
