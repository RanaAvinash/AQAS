import { useEffect, useState } from "react";
import { aiApi, AiSummary, api, CodeSuggestion, DocumentFull, Reference } from "./api";

/**
 * AI help for one file: a summary, and suggested coding that a person accepts or
 * rejects one passage at a time. Hidden entirely when AI is switched off.
 */
export default function AiPanel({
  doc,
  onCoded,
}: {
  doc: DocumentFull;
  onCoded: (references: Reference[]) => void;
}) {
  const [available, setAvailable] = useState(false);
  const [open, setOpen] = useState(false);
  const [summary, setSummary] = useState<AiSummary | null>(null);
  const [suggestions, setSuggestions] = useState<CodeSuggestion[]>([]);
  const [allowNew, setAllowNew] = useState(true);
  const [busy, setBusy] = useState<"summary" | "suggest" | "sentiment" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    api
      .health()
      .then((h) => current && setAvailable(h.ai_available))
      .catch(() => current && setAvailable(false));
    return () => {
      current = false;
    };
  }, []);

  useEffect(() => {
    if (!available) return;
    let current = true;
    Promise.all([aiApi.summary(doc.id), aiApi.suggestions(doc.id)])
      .then(([s, list]) => {
        if (!current) return;
        setSummary(s);
        setSuggestions(list);
        if (s || list.length) setOpen(true);
      })
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [available, doc.id]);

  if (!available) return null;

  const run = async (kind: "summary" | "suggest" | "sentiment") => {
    setBusy(kind);
    setError(null);
    try {
      if (kind === "summary") setSummary(await aiApi.summarize(doc.id));
      else {
        // Each run replaces the pending suggestions of its own kind only.
        const fresh =
          kind === "suggest"
            ? await aiApi.suggest(doc.id, allowNew)
            : await aiApi.sentiment(doc.id);
        const kept = kind === "suggest" ? "sentiment" : "codes";
        setSuggestions((list) =>
          [...list.filter((s) => s.kind === kept), ...fresh].sort(
            (a, b) => a.start - b.start || a.id - b.id,
          ),
        );
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const decide = async (s: CodeSuggestion, accept: boolean) => {
    setError(null);
    try {
      if (accept) {
        const result = await aiApi.accept(s.id);
        onCoded(result.references);
        // Accepting a new code can turn other suggestions for it into existing-code ones.
        setSuggestions(await aiApi.suggestions(doc.id));
      } else {
        await aiApi.reject(s.id);
        setSuggestions((list) => list.filter((x) => x.id !== s.id));
      }
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const acceptAll = async (kind: CodeSuggestion["kind"]) => {
    setError(null);
    try {
      const result = await aiApi.acceptAll(doc.id, kind);
      onCoded(result.references);
      setSuggestions((list) => list.filter((s) => s.kind !== kind));
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const thematic = suggestions.filter((s) => s.kind === "codes");
  const sentiment = suggestions.filter((s) => s.kind === "sentiment");

  return (
    <section className="ai-panel" aria-label="AI assistant">
      <div className="ai-head">
        <button type="button" className="link" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "▾" : "▸"} AI assistant
        </button>
        <span className="ai-badge">AI</span>
        <span className="hint">Sends this file's text to Claude (Anthropic) when you ask.</span>
      </div>
      {open && (
        <div className="ai-body">
          {error && <p className="error">{error}</p>}
          <div className="ai-actions">
            <button type="button" disabled={busy !== null} onClick={() => run("summary")}>
              {busy === "summary" ? "Summarising…" : summary ? "Summarise again" : "Summarise"}
            </button>
            <button type="button" disabled={busy !== null} onClick={() => run("suggest")}>
              {busy === "suggest" ? "Reading the file…" : "Suggest coding"}
            </button>
            <label className="check">
              <input
                type="checkbox"
                checked={allowNew}
                onChange={(e) => setAllowNew(e.target.checked)}
              />
              Allow new codes
            </label>
            <button type="button" disabled={busy !== null} onClick={() => run("sentiment")}>
              {busy === "sentiment" ? "Rating sentiment…" : "Rate sentiment"}
            </button>
          </div>
          {summary && (
            <div className="ai-summary">
              <h4>Summary</h4>
              <p>{summary.summary}</p>
              {summary.key_points.length > 0 && (
                <ul>
                  {summary.key_points.map((k) => (
                    <li key={k}>{k}</li>
                  ))}
                </ul>
              )}
              <p className="hint">AI-generated by {summary.model}. Check it against the text.</p>
            </div>
          )}
          {thematic.length > 0 && (
            <SuggestionList
              title="Suggested coding"
              items={thematic}
              onDecide={decide}
              onAcceptAll={() => acceptAll("codes")}
            />
          )}
          {sentiment.length > 0 && (
            <SuggestionList
              title="Sentiment"
              items={sentiment}
              onDecide={decide}
              onAcceptAll={() => acceptAll("sentiment")}
            />
          )}
          {suggestions.length > 0 && (
            <p className="hint">
              Accepted passages are coded as “ai”, so you can tell them apart and compare them with
              your own coding under Queries → Coding comparison. Sentiment codes go under a
              “Sentiment” code; neutral passages are left uncoded.
            </p>
          )}
        </div>
      )}
    </section>
  );
}

function SuggestionList({
  title,
  items,
  onDecide,
  onAcceptAll,
}: {
  title: string;
  items: CodeSuggestion[];
  onDecide: (s: CodeSuggestion, accept: boolean) => void;
  onAcceptAll: () => void;
}) {
  const label = (s: CodeSuggestion) =>
    s.kind === "sentiment" ? `Sentiment: ${s.code_name}` : s.code_name;
  return (
    <div className="ai-suggestions">
      <div className="ai-list-head">
        <h4>
          {title} ({items.length})
        </h4>
        <button
          type="button"
          onClick={onAcceptAll}
          aria-label={`Accept all ${title.toLowerCase()}`}
        >
          Accept all
        </button>
      </div>
      <ul>
        {items.map((s) => (
          <li key={s.id}>
            <div className="ai-suggestion-code">
              {s.kind === "sentiment" && (
                <span className={`ai-tone ${s.code_name.includes("negative") ? "neg" : "pos"}`}>
                  {s.code_name.includes("negative") ? "−" : "+"}
                </span>
              )}
              {s.code_name}
              {s.is_new_code && <span className="ai-new">new code</span>}
            </div>
            <blockquote>{s.text}</blockquote>
            <p className="hint">{s.rationale}</p>
            <div className="ai-decide">
              <button
                type="button"
                aria-label={`Accept ${label(s)}: ${s.text}`}
                onClick={() => onDecide(s, true)}
              >
                Accept
              </button>
              <button
                type="button"
                aria-label={`Reject ${label(s)}: ${s.text}`}
                onClick={() => onDecide(s, false)}
              >
                Reject
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
