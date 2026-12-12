import { useCallback, useEffect, useState } from "react";
import { Memo, memosApi } from "./api";

const LINK_LABEL = { document: "File", code: "Code", case: "Case" } as const;

export default function MemosView({
  projectId,
  openMemoId,
}: {
  projectId: number;
  openMemoId?: number | null;
}) {
  const [memos, setMemos] = useState<Memo[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(openMemoId ?? null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(
    () =>
      memosApi
        .list(projectId)
        .then(setMemos)
        .catch((e: Error) => setError(e.message)),
    [projectId],
  );
  useEffect(() => {
    refresh();
  }, [refresh]);
  useEffect(() => {
    if (openMemoId) setSelectedId(openMemoId);
  }, [openMemoId]);

  const selected = memos.find((m) => m.id === selectedId) ?? null;

  async function save(id: number, title: string, body: string): Promise<boolean> {
    try {
      const memo = await memosApi.update(id, { title, body });
      setMemos((prev) => [memo, ...prev.filter((m) => m.id !== memo.id)]);
      setError(null);
      return true;
    } catch (err) {
      setError((err as Error).message);
      return false;
    }
  }

  async function create() {
    try {
      const memo = await memosApi.create(projectId, "Untitled memo");
      setMemos((prev) => [memo, ...prev]);
      setSelectedId(memo.id);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function remove(memo: Memo) {
    if (!window.confirm(`Delete memo "${memo.title}"?`)) return;
    try {
      await memosApi.remove(memo.id);
      setSelectedId(null);
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="memos">
      <section aria-label="Memos">
        <div className="toolbar">
          <h2>Memos</h2>
          <button type="button" onClick={create}>
            New memo
          </button>
        </div>
        {error && <p className="error">{error}</p>}
        <ul className="memo-list">
          {memos.map((m) => (
            <li key={m.id} className={m.id === selectedId ? "selected" : undefined}>
              <button type="button" className="link" onClick={() => setSelectedId(m.id)}>
                {m.title}
              </button>
              <span className="hint">
                {m.link ? `${LINK_LABEL[m.link.type]}: ${m.link_name}` : "Project memo"} ·{" "}
                {new Date(m.updated_at).toLocaleDateString()}
              </span>
            </li>
          ))}
        </ul>
        {memos.length === 0 && (
          <p>No memos yet. Write one here, or open a linked memo from a file, code or case.</p>
        )}
      </section>
      {selected && <MemoEditor key={selected.id} memo={selected} onSave={save} onDelete={remove} />}
    </div>
  );
}

function MemoEditor({
  memo,
  onSave,
  onDelete,
}: {
  memo: Memo;
  onSave: (id: number, title: string, body: string) => Promise<boolean>;
  onDelete: (memo: Memo) => void;
}) {
  const [title, setTitle] = useState(memo.title);
  const [body, setBody] = useState(memo.body);
  const [status, setStatus] = useState<string | null>(null);
  const dirty = title !== memo.title || body !== memo.body;

  async function save() {
    if (!dirty || !title.trim()) return;
    if (await onSave(memo.id, title, body)) setStatus("Saved");
  }

  return (
    <section className="memo-editor" aria-label={`Memo ${memo.title}`}>
      <input
        aria-label="Memo title"
        className="memo-title"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        onBlur={save}
      />
      <p className="hint">
        {memo.link
          ? `Linked to ${LINK_LABEL[memo.link.type].toLowerCase()} "${memo.link_name}"`
          : "Project memo"}
      </p>
      <textarea
        aria-label="Memo text"
        value={body}
        onChange={(e) => setBody(e.target.value)}
        onBlur={save}
        placeholder="Write your thoughts, decisions and emerging ideas…"
      />
      <div className="toolbar">
        <button type="button" disabled={!dirty || !title.trim()} onClick={save}>
          Save
        </button>
        <span className="hint" role="status">
          {dirty ? "Unsaved changes" : status}
        </span>
        <button type="button" className="danger" onClick={() => onDelete(memo)}>
          Delete memo
        </button>
      </div>
    </section>
  );
}
