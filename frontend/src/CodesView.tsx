import { FormEvent, useEffect, useState } from "react";
import { Code, CodeReference, codesApi, LinkType } from "./api";
import CodebookReview from "./CodebookReview";
import CodePicker from "./CodePicker";
import { descendantIds, flattenTree } from "./text";

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export default function CodesView({
  projectId,
  codes,
  onChanged,
  onOpenDocument,
  onOpenMemo,
  openCodeId,
}: {
  openCodeId?: number | null;
  projectId: number;
  codes: Code[];
  onChanged: () => void;
  onOpenDocument: (documentId: number) => void;
  onOpenMemo: (type: LinkType, id: number, name: string) => void;
}) {
  const [selectedId, setSelectedId] = useState<number | null>(openCodeId ?? null);
  const [refs, setRefs] = useState<CodeReference[]>([]);
  const [newName, setNewName] = useState("");
  const [asChild, setAsChild] = useState(false);
  const [renaming, setRenaming] = useState("");
  const [mergeTarget, setMergeTarget] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const selected = codes.find((c) => c.id === selectedId) ?? null;

  useEffect(() => {
    if (selectedId === null) return setRefs([]);
    codesApi
      .references(selectedId)
      .then(setRefs)
      .catch((e: Error) => setError(e.message));
  }, [selectedId, codes]);

  useEffect(() => {
    setRenaming(selected?.name ?? "");
    setMergeTarget(null);
  }, [selected?.id, selected?.name]);

  async function run(action: () => Promise<unknown>) {
    try {
      await action();
      setError(null);
      onChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  function onCreate(e: FormEvent) {
    e.preventDefault();
    const name = newName.trim();
    if (!name) return;
    run(async () => {
      const parent_id = asChild && selected ? selected.id : null;
      const code = await codesApi.create(projectId, { name, parent_id });
      setNewName("");
      setSelectedId(code.id);
    });
  }

  function onDelete(code: Code) {
    const msg = `Delete "${code.name}", its child codes and all their coding?`;
    if (!window.confirm(msg)) return;
    run(async () => {
      await codesApi.remove(code.id);
      setSelectedId(null);
    });
  }

  function onMerge(code: Code) {
    const target = codes.find((c) => c.id === mergeTarget);
    if (!target) return;
    if (!window.confirm(`Merge "${code.name}" into "${target.name}"?`)) return;
    run(async () => {
      await codesApi.merge(code.id, target.id);
      setSelectedId(target.id);
    });
  }

  return (
    <div className="codes">
      <section className="code-tree" aria-label="Codes">
        <h2>Codes</h2>
        <form onSubmit={onCreate} className="stack">
          <input
            aria-label="New code"
            placeholder="New code name"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
          />
          <label className="check">
            <input
              type="checkbox"
              checked={asChild}
              disabled={!selected}
              onChange={(e) => setAsChild(e.target.checked)}
            />
            Inside {selected ? `"${selected.name}"` : "the selected code"}
          </label>
          <button type="submit">Add code</button>
        </form>
        {error && <p className="error">{error}</p>}
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th title="Files coded">Files</th>
              <th title="Coded references">Refs</th>
            </tr>
          </thead>
          <tbody>
            {flattenTree(codes).map(({ item, depth }) => (
              <tr key={item.id} className={item.id === selectedId ? "selected" : undefined}>
                <td style={{ paddingLeft: 4 + depth * 18 }}>
                  <span className="swatch" style={{ background: item.color }} />
                  <button type="button" className="link" onClick={() => setSelectedId(item.id)}>
                    {item.name}
                  </button>
                </td>
                <td>{item.document_count}</td>
                <td>{item.reference_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {codes.length === 0 && <p>No codes yet. Add one here or while reading a file.</p>}
        {codes.length > 0 && <CodebookReview projectId={projectId} onChanged={onChanged} />}
      </section>

      {selected && (
        <section className="code-detail" aria-label={`Code ${selected.name}`}>
          <div className="code-actions">
            <input
              aria-label="Code name"
              value={renaming}
              onChange={(e) => setRenaming(e.target.value)}
            />
            <button
              type="button"
              disabled={!renaming.trim() || renaming === selected.name}
              onClick={() => run(() => codesApi.update(selected.id, { name: renaming }))}
            >
              Rename
            </button>
            <input
              type="color"
              aria-label="Code colour"
              value={selected.color}
              onChange={(e) => run(() => codesApi.update(selected.id, { color: e.target.value }))}
            />
            {selected.parent_id !== null && (
              <button
                type="button"
                onClick={() => run(() => codesApi.update(selected.id, { move_to_root: true }))}
              >
                Move to top level
              </button>
            )}
            <button type="button" onClick={() => onOpenMemo("code", selected.id, selected.name)}>
              Code memo
            </button>
            <button type="button" className="danger" onClick={() => onDelete(selected)}>
              Delete
            </button>
          </div>
          <div className="code-actions">
            <CodePicker
              codes={codes}
              value={mergeTarget}
              onChange={setMergeTarget}
              label="Merge into"
              placeholder="Merge into…"
              exclude={descendantIds(codes, selected.id)}
            />
            <button type="button" disabled={mergeTarget === null} onClick={() => onMerge(selected)}>
              Merge
            </button>
          </div>
          <h3>
            {plural(selected.reference_count, "reference")} in{" "}
            {plural(selected.document_count, "file")}
          </h3>
          <ol className="references">
            {refs.map((r) => (
              <li key={r.id}>
                <button
                  type="button"
                  className="link"
                  onClick={() => onOpenDocument(r.document_id)}
                >
                  {r.document_name}
                </button>
                <blockquote>{r.text}</blockquote>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}
