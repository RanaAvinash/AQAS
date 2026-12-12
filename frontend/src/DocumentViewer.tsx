import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Code, codesApi, codingApi, DocumentFull, Reference } from "./api";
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
}: {
  doc: DocumentFull;
  codes: Code[];
  onCodesChanged: () => void;
}) {
  const [refs, setRefs] = useState<Reference[]>([]);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [codeId, setCodeId] = useState<number | null>(null);
  const [newCode, setNewCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const textRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setSelection(null);
    codingApi.list(doc.id).then(setRefs).catch((e: Error) => setError(e.message));
  }, [doc.id]);

  const codeById = useMemo(() => new Map(codes.map((c) => [c.id, c])), [codes]);
  const segments = useMemo(() => segment(doc.content, refs), [doc.content, refs]);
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

  return (
    <article className="viewer" aria-label={doc.name}>
      <h2>{doc.name}</h2>
      <div className="coding-bar" role="toolbar" aria-label="Coding">
        <span className="selection-info">
          {selection
            ? `Selected ${selection.end - selection.start} characters`
            : "Select text to code it"}
        </span>
        <CodePicker codes={codes} value={codeId} onChange={setCodeId} label="Code to apply" />
        <button type="button" disabled={!selection || codeId === null} onClick={() => apply("code")}>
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
      </div>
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
          if (s.codeIds.length === 0) return <span key={s.start}>{s.text}</span>;
          const colors = s.codeIds.map((id) => codeById.get(id)?.color ?? "#888888");
          const names = s.codeIds.map((id) => codeById.get(id)?.name ?? "").join(", ");
          return (
            <mark
              key={s.start}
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
    </article>
  );
}
