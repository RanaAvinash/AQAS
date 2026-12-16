import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Annotation,
  annotationsApi,
  Case,
  caseCodingApi,
  CaseReference,
  casesApi,
  Code,
  codesApi,
  codingApi,
  DocumentFull,
  DocumentSummary,
  linksApi,
  Reference,
  SeeAlsoLink,
} from "./api";
import AiPanel from "./AiPanel";
import MediaPanel from "./MediaPanel";
import CodePicker from "./CodePicker";
import CodingStripes, { StripeItem } from "./CodingStripes";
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
  documents = [],
  onOpenDocument,
  onDocumentChanged,
}: {
  doc: DocumentFull;
  codes: Code[];
  onCodesChanged: () => void;
  onOpenMemo?: () => void;
  documents?: DocumentSummary[];
  onOpenDocument?: (id: number) => void;
  /** Called when the file's text changed (a new transcript), so it is loaded again. */
  onDocumentChanged?: () => void;
}) {
  const [links, setLinks] = useState<SeeAlsoLink[]>([]);
  const [linkTarget, setLinkTarget] = useState<number | null>(null);
  const [linking, setLinking] = useState(false);
  const [refs, setRefs] = useState<Reference[]>([]);
  const [annotations, setAnnotations] = useState<Annotation[]>([]);
  const [noteDraft, setNoteDraft] = useState<string | null>(null);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [codeId, setCodeId] = useState<number | null>(null);
  const [newCode, setNewCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const textRef = useRef<HTMLDivElement>(null);
  const scrollerRef = useRef<HTMLDivElement>(null);
  const [cases, setCases] = useState<Case[]>([]);
  const [caseRefs, setCaseRefs] = useState<CaseReference[]>([]);
  const [caseId, setCaseId] = useState<number | null>(null);
  const [showStripes, setShowStripes] = useState(true);

  useEffect(() => {
    casesApi
      .list(doc.project_id)
      .then(setCases)
      .catch(() => setCases([]));
  }, [doc.project_id]);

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
    setLinking(false);
    caseCodingApi
      .list(doc.id)
      .then(setCaseRefs)
      .catch((e: Error) => setError(e.message));
    linksApi
      .forDocument(doc.id)
      .then(setLinks)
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

  const stripeItems = useMemo<StripeItem[]>(() => {
    const items: StripeItem[] = codesHere.map(({ code }) => ({
      key: `code-${code.id}`,
      label: code.name,
      color: code.color,
      spans: refs.filter((r) => r.code_id === code.id),
    }));
    const caseIds = [...new Set(caseRefs.map((r) => r.case_id))];
    for (const id of caseIds) {
      const c = cases.find((x) => x.id === id);
      if (!c) continue;
      items.push({
        key: `case-${id}`,
        label: `Case: ${c.name}`,
        color: "#6b7280",
        spans: caseRefs.filter((r) => r.case_id === id),
      });
    }
    return items;
  }, [codesHere, refs, caseRefs, cases]);

  async function applyCase(action: "code" | "uncode") {
    if (!selection || caseId === null) return;
    try {
      const fn = action === "code" ? caseCodingApi.code : caseCodingApi.uncode;
      setCaseRefs(await fn(doc.id, caseId, selection.start, selection.end));
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }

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

  async function saveLink() {
    if (!selection || linkTarget === null) return;
    try {
      const link = await linksApi.create(doc.id, {
        start: selection.start,
        end: selection.end,
        target_document_id: linkTarget,
      });
      setLinks((prev) => [...prev, link]);
      setLinking(false);
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function removeLink(id: number) {
    try {
      await linksApi.remove(id);
      setLinks((prev) => prev.filter((l) => l.id !== id));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const passage = (start: number, end: number) =>
    Array.from(doc.content).slice(start, end).join("");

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
        {cases.length > 0 && (
          <>
            <select
              aria-label="Case to apply"
              value={caseId ?? ""}
              onChange={(e) => setCaseId(e.target.value ? Number(e.target.value) : null)}
            >
              <option value="">Choose a case…</option>
              {cases.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={!selection || caseId === null}
              onClick={() => applyCase("code")}
            >
              Code at case
            </button>
            <button
              type="button"
              disabled={!selection || caseId === null}
              onClick={() => applyCase("uncode")}
            >
              Uncode case
            </button>
          </>
        )}
        <button type="button" disabled={!selection} onClick={() => setNoteDraft("")}>
          Annotate
        </button>
        {onOpenDocument && (
          <button type="button" disabled={!selection} onClick={() => setLinking(true)}>
            See also…
          </button>
        )}
      </div>
      {linking && selection && (
        <div className="note-form">
          <p className="hint">Link “{selection.text.slice(0, 80)}” to another file</p>
          <select
            aria-label="Link target"
            value={linkTarget ?? ""}
            onChange={(e) => setLinkTarget(e.target.value ? Number(e.target.value) : null)}
          >
            <option value="">Choose a file…</option>
            {documents
              .filter((d) => d.id !== doc.id)
              .map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
          </select>
          <button type="button" disabled={linkTarget === null} onClick={saveLink}>
            Save link
          </button>
          <button type="button" onClick={() => setLinking(false)}>
            Cancel
          </button>
        </div>
      )}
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
      {stripeItems.length > 0 && (
        <label className="check stripes-toggle">
          <input
            type="checkbox"
            checked={showStripes}
            onChange={(e) => setShowStripes(e.target.checked)}
          />
          Show coding stripes
        </label>
      )}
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
      {(doc.kind === "audio" || doc.kind === "video") && (
        <MediaPanel
          doc={doc}
          selection={selection}
          onTranscriptChanged={() => onDocumentChanged?.()}
        />
      )}
      <AiPanel
        doc={doc}
        onCoded={(next) => {
          setRefs(next);
          onCodesChanged();
        }}
      />
      <div className="document-scroll" ref={scrollerRef}>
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
        {showStripes && (
          <CodingStripes
            scrollerRef={scrollerRef}
            textRef={textRef}
            items={stripeItems}
            version={segments}
          />
        )}
      </div>
      {links.length > 0 && (
        <section className="annotations" aria-label="See also">
          <h3>See also ({links.length})</h3>
          <ul>
            {links.map((l) =>
              l.direction === "outgoing" ? (
                <li key={l.id}>
                  “{passage(l.start, l.end)}” →{" "}
                  <button
                    type="button"
                    className="link"
                    onClick={() => onOpenDocument?.(l.target_document_id)}
                  >
                    {l.target_document_name}
                  </button>
                  {l.target_text && <span className="hint"> “{l.target_text}”</span>}
                  <button
                    type="button"
                    className="icon"
                    aria-label={`Delete link to ${l.target_document_name}`}
                    onClick={() => removeLink(l.id)}
                  >
                    Delete
                  </button>
                </li>
              ) : (
                <li key={l.id}>
                  Linked from{" "}
                  <button
                    type="button"
                    className="link"
                    onClick={() => onOpenDocument?.(l.document_id)}
                  >
                    {l.source_document_name}
                  </button>
                </li>
              ),
            )}
          </ul>
        </section>
      )}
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
