import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Annotation,
  annotationsApi,
  Code,
  codesApi,
  codingApi,
  DocumentFull,
  Reference,
} from "./api";
import CodePicker from "./CodePicker";
import { segment, utf16ToCodePoint } from "./text";

interface Selection {
  start: number;
  end: number;
  text: string;
}

function hexToRgba(hex: string, alpha: number): string {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

/** Offsets of the current DOM selection within `container`, in code points. */
function readSelection(container: HTMLElement, content: string): Selection | null {
  const sel = window.getSelection();
  if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return null;
  const range = sel.getRangeAt(0);
  if (!container.contains(range.startContainer) || !container.contains(range.endContainer)) {
    return null;
  }
  const before = document.createRange();
  before.setStart(container, 0);
  before.setEnd(range.startContainer, range.startOffset);
  const startUtf16 = before.toString().length;
  const endUtf16 = startUtf16 + range.toString().length;
  const start = utf16ToCodePoint(content, startUtf16);
  const end = utf16ToCodePoint(content, endUtf16);
  return end > start ? { start, end, text: range.toString() } : null;
}

export default function DocumentViewer({
  doc,
  codes,
  onCodesChanged,
  onOpenMemo,
}: {
  doc: DocumentFull;
  codes: Code[];
  onCodesChanged: () => void;
  onOpenMemo?: () => void;
}) {
  const [refs, setRefs] = useState<Reference[]>([]);
  const [annotations, setAnnotations] = useState<Annotation[]>([]);
  const [noteDraft, setNoteDraft] = useState<string | null>(null);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [codeId, setCodeId] = useState<number | null>(null);
  const [newCode, setNewCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const textRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setSelection(null);
    setNoteDraft(null);
    codingApi
      .list(doc.id)
      .then(setRefs)
      .catch((e: Error) => setError(e.message));
    annotationsApi
      .forDocument(doc.id)
      .then(setAnnotations)
      .catch((e: Error) => setError(e.message));
  }, [doc.id]);

  const codeById = useMemo(() => new Map(codes.map((c) => [c.id, c])), [codes]);
  const segments = useMemo(
    () => segment(doc.content, refs, annotations),
    [doc.content, refs, annotations],
  );
  const codesHere = useMemo(() => {
    const counts = new Map<number, number>();
    refs.forEach((r) => counts.set(r.code_id, (counts.get(r.code_id) ?? 0) + 1));
    return [...counts.entries()]
      .map(([id, count]) => ({ code: codeById.get(id), count }))
      .filter((x): x is { code: Code; count: number } => !!x.code)
      .sort((a, b) => a.code.name.localeCompare(b.code.name));
  }, [refs, codeById]);

  const onMouseUp = useCallback(() => {
    if (textRef.current) setSelection(readSelection(textRef.current, doc.content));
  }, [doc.content]);

  async function apply(action: "code" | "uncode", id: number | null = codeId) {
    if (!selection || id === null) return;
    try {
      const fn = action === "code" ? codingApi.code : codingApi.uncode;
      setRefs(await fn(doc.id, id, selection.start, selection.end));
      setError(null);
      onCodesChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function codeAtNew() {
    const name = newCode.trim();
    if (!name || !selection) return;
    try {
      const code = await codesApi.create(doc.project_id, { name });
      setNewCode("");
      setCodeId(code.id);
      await apply("code", code.id);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function saveNote() {
    if (!selection || !noteDraft?.trim()) return;
    try {
      const note = await annotationsApi.create(doc.id, selection.start, selection.end, noteDraft);
      setAnnotations((prev) => [...prev, note].sort((a, b) => a.start - b.start));
      setNoteDraft(null);
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function removeNote(id: number) {
    try {
      await annotationsApi.remove(id);
      setAnnotations((prev) => prev.filter((a) => a.id !== id));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <article className="viewer" aria-label={doc.name}>
      <div className="viewer-header">
        <h2>{doc.name}</h2>
        {onOpenMemo && (
          <button type="button" onClick={onOpenMemo}>
            File memo
          </button>
        )}
      </div>
      <div className="coding-bar" role="toolbar" aria-label="Coding">
        <span className="selection-info">
          {selection
            ? `Selected ${selection.end - selection.start} characters`
            : "Select text to code it"}
        </span>
        <CodePicker codes={codes} value={codeId} onChange={setCodeId} label="Code to apply" />
        <button
          type="button"
          disabled={!selection || codeId === null}
          onClick={() => apply("code")}
        >
          Code
        </button>
        <button
          type="button"
          disabled={!selection || codeId === null}
          onClick={() => apply("uncode")}
        >
          Uncode
        </button>
        <input
          aria-label="New code name"
          placeholder="or new code…"
          value={newCode}
          onChange={(e) => setNewCode(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && codeAtNew()}
        />
        <button type="button" disabled={!selection || !newCode.trim()} onClick={codeAtNew}>
          Code at new
        </button>
        <button type="button" disabled={!selection} onClick={() => setNoteDraft("")}>
          Annotate
        </button>
      </div>
      {noteDraft !== null && selection && (
        <div className="note-form">
          <p className="hint">Annotation on “{selection.text.slice(0, 80)}”</p>
          <textarea
            aria-label="Annotation text"
            value={noteDraft}
            onChange={(e) => setNoteDraft(e.target.value)}
            autoFocus
          />
          <button type="button" disabled={!noteDraft.trim()} onClick={saveNote}>
            Save annotation
          </button>
          <button type="button" onClick={() => setNoteDraft(null)}>
            Cancel
          </button>
        </div>
      )}
      {error && <p className="error">{error}</p>}
      {codesHere.length > 0 && (
        <ul className="coded-at" aria-label="Codes in this file">
          {codesHere.map(({ code, count }) => (
            <li key={code.id}>
              <span className="swatch" style={{ background: code.color }} />
              {code.name} ({count})
            </li>
          ))}
        </ul>
      )}
      <div className="document-text" ref={textRef} onMouseUp={onMouseUp} onKeyUp={onMouseUp}>
        {segments.map((s) => {
          const noted = s.annotationIds.length > 0 ? "annotated" : undefined;
          if (s.codeIds.length === 0)
            return (
              <span key={s.start} className={noted}>
                {s.text}
              </span>
            );
          const colors = s.codeIds.map((id) => codeById.get(id)?.color ?? "#888888");
          const names = s.codeIds.map((id) => codeById.get(id)?.name ?? "").join(", ");
          return (
            <mark
              key={s.start}
              className={noted}
              title={names}
              data-codes={names}
              style={{
                background: hexToRgba(colors[0], 0.22),
                boxShadow: colors
                  .slice(0, 4)
                  .map((c, i) => `inset 0 -${2 * (i + 1)}px 0 ${c}`)
                  .join(", "),
              }}
            >
              {s.text}
            </mark>
          );
        })}
      </div>
      {annotations.length > 0 && (
        <section className="annotations" aria-label="Annotations">
          <h3>Annotations ({annotations.length})</h3>
          <ol>
            {annotations.map((a) => (
              <li key={a.id}>
                <blockquote>{a.text}</blockquote>
                <p>{a.body}</p>
                <button
                  type="button"
                  className="icon"
                  aria-label={`Delete annotation ${a.body}`}
                  onClick={() => removeNote(a.id)}
                >
                  Delete
                </button>
              </li>
            ))}
          </ol>
        </section>
      )}
    </article>
  );
}
