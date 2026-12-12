import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, casesApi, codesApi, ItemSet, SetItemType, setsApi } from "./api";

const TYPE_LABEL: Record<SetItemType, string> = { document: "File", case: "Case", code: "Code" };

interface Option {
  type: SetItemType;
  id: number;
  name: string;
}

export default function SetsView({ projectId }: { projectId: number }) {
  const [sets, setSets] = useState<ItemSet[]>([]);
  const [options, setOptions] = useState<Option[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [newName, setNewName] = useState("");
  const [toAdd, setToAdd] = useState("");
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const [s, docs, cases, codes] = await Promise.all([
      setsApi.list(projectId),
      api.listDocuments(projectId),
      casesApi.list(projectId),
      codesApi.list(projectId),
    ]);
    setSets(s);
    setOptions([
      ...docs.map((d) => ({ type: "document" as const, id: d.id, name: d.name })),
      ...cases.map((c) => ({ type: "case" as const, id: c.id, name: c.name })),
      ...codes.map((c) => ({ type: "code" as const, id: c.id, name: c.name })),
    ]);
  }, [projectId]);

  useEffect(() => {
    refresh().catch((e: Error) => setError(e.message));
  }, [refresh]);

  const selected = sets.find((s) => s.id === selectedId) ?? null;
  const inSet = new Set(selected?.members.map((m) => `${m.type}:${m.id}`));
  const available = options.filter((o) => !inSet.has(`${o.type}:${o.id}`));

  async function run(action: () => Promise<unknown>) {
    try {
      await action();
      await refresh();
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  function onCreate(e: FormEvent) {
    e.preventDefault();
    const name = newName.trim();
    if (!name) return;
    run(async () => {
      const s = await setsApi.create(projectId, name);
      setNewName("");
      setSelectedId(s.id);
    });
  }

  function onAdd() {
    if (!selected || !toAdd) return;
    const [type, id] = toAdd.split(":");
    run(async () => {
      await setsApi.addMembers(selected.id, [{ type: type as SetItemType, id: Number(id) }]);
      setToAdd("");
    });
  }

  return (
    <div className="sets">
      <section aria-label="Sets">
        <h2>Sets</h2>
        <p className="hint">Group files, cases and codes to compare or query them together.</p>
        <form onSubmit={onCreate} className="toolbar">
          <input
            aria-label="New set"
            placeholder="New set, e.g. Night-shift staff"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
          />
          <button type="submit">Add set</button>
        </form>
        {error && <p className="error">{error}</p>}
        <ul className="memo-list">
          {sets.map((s) => (
            <li key={s.id} className={s.id === selectedId ? "selected" : undefined}>
              <button type="button" className="link" onClick={() => setSelectedId(s.id)}>
                {s.name}
              </button>
              <span className="hint">
                {s.members.length} {s.members.length === 1 ? "item" : "items"}
              </span>
            </li>
          ))}
        </ul>
        {sets.length === 0 && <p>No sets yet.</p>}
      </section>
      {selected && (
        <section className="code-detail" aria-label={`Set ${selected.name}`}>
          <h3>{selected.name}</h3>
          <div className="toolbar">
            <select
              aria-label="Item to add"
              value={toAdd}
              onChange={(e) => setToAdd(e.target.value)}
            >
              <option value="">Add a file, case or code…</option>
              {(["document", "case", "code"] as const).map((type) => (
                <optgroup key={type} label={`${TYPE_LABEL[type]}s`}>
                  {available
                    .filter((o) => o.type === type)
                    .map((o) => (
                      <option key={`${o.type}:${o.id}`} value={`${o.type}:${o.id}`}>
                        {o.name}
                      </option>
                    ))}
                </optgroup>
              ))}
            </select>
            <button type="button" disabled={!toAdd} onClick={onAdd}>
              Add to set
            </button>
          </div>
          <ul className="set-members">
            {selected.members.map((m) => (
              <li key={`${m.type}:${m.id}`}>
                <span className="tag">{TYPE_LABEL[m.type]}</span> {m.name}
                <button
                  type="button"
                  className="icon"
                  aria-label={`Remove ${m.name} from set`}
                  onClick={() =>
                    run(() => setsApi.removeMembers(selected.id, [{ type: m.type, id: m.id }]))
                  }
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
          {selected.members.length === 0 && <p>This set is empty.</p>}
          <button
            type="button"
            className="danger"
            onClick={() =>
              window.confirm(`Delete set "${selected.name}"? Its items stay in the project.`) &&
              run(async () => {
                await setsApi.remove(selected.id);
                setSelectedId(null);
              })
            }
          >
            Delete set
          </button>
        </section>
      )}
    </div>
  );
}
