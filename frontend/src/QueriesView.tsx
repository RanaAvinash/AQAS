import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  Case,
  casesApi,
  Classification,
  Code,
  codesApi,
  codingApi,
  CodingQueryResult,
  ItemSet,
  queriesApi,
  QueryScope,
  setsApi,
  WordCount,
  WordFrequencyResult,
} from "./api";
import { flattenTree } from "./text";

type Tab = "words" | "coding";

interface ScopeState {
  setId: string;
  caseId: string;
  attributeId: string;
  attributeValue: string;
}

const EMPTY_SCOPE: ScopeState = {
  setId: "",
  caseId: "",
  attributeId: "",
  attributeValue: "",
};

function toScope(s: ScopeState): QueryScope {
  const scope: QueryScope = {};
  if (s.setId) scope.set_id = Number(s.setId);
  if (s.caseId) scope.case_ids = [Number(s.caseId)];
  if (s.attributeId && s.attributeValue.trim()) {
    scope.attribute_id = Number(s.attributeId);
    scope.attribute_value = s.attributeValue.trim();
  }
  return scope;
}

export default function QueriesView({
  projectId,
  codes,
  onCodesChanged,
  onOpenDocument,
}: {
  projectId: number;
  codes: Code[];
  onCodesChanged: () => void;
  onOpenDocument: (id: number) => void;
}) {
  const [tab, setTab] = useState<Tab>("words");
  const [sets, setSets] = useState<ItemSet[]>([]);
  const [cases, setCases] = useState<Case[]>([]);
  const [classifications, setClassifications] = useState<Classification[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    Promise.all([
      setsApi.list(projectId),
      casesApi.list(projectId),
      casesApi.classifications(projectId),
    ])
      .then(([s, c, k]) => {
        if (!current) return;
        setSets(s.filter((x) => x.members.some((m) => m.type === "document")));
        setCases(c);
        setClassifications(k);
      })
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [projectId]);

  const scopeProps = { sets, cases, classifications };

  return (
    <section className="queries" aria-label="Queries">
      <h2>Queries</h2>
      {error && <p className="error">{error}</p>}
      <div className="tabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "words"}
          onClick={() => setTab("words")}
        >
          Word frequency
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "coding"}
          onClick={() => setTab("coding")}
        >
          Coding query
        </button>
      </div>
      {tab === "words" ? (
        <WordFrequencyPanel projectId={projectId} codes={codes} {...scopeProps} />
      ) : (
        <CodingQueryPanel
          projectId={projectId}
          codes={codes}
          onCodesChanged={onCodesChanged}
          onOpenDocument={onOpenDocument}
          {...scopeProps}
        />
      )}
    </section>
  );
}

function ScopeFields({
  value,
  onChange,
  sets,
  cases,
  classifications,
}: {
  value: ScopeState;
  onChange: (s: ScopeState) => void;
  sets: ItemSet[];
  cases: Case[];
  classifications: Classification[];
}) {
  const set = (patch: Partial<ScopeState>) => onChange({ ...value, ...patch });
  const attributes = classifications.flatMap((k) =>
    k.attributes.map((a) => ({ ...a, label: `${k.name}: ${a.name}` })),
  );
  return (
    <fieldset className="query-scope">
      <legend>Look in</legend>
      <label>
        Files
        <select value={value.setId} onChange={(e) => set({ setId: e.target.value })}>
          <option value="">All files</option>
          {sets.map((s) => (
            <option key={s.id} value={s.id}>
              Files in set “{s.name}”
            </option>
          ))}
        </select>
      </label>
      <label>
        Case
        <select value={value.caseId} onChange={(e) => set({ caseId: e.target.value })}>
          <option value="">Any case</option>
          {cases.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      {attributes.length > 0 && (
        <label>
          Cases where
          <select
            value={value.attributeId}
            onChange={(e) => set({ attributeId: e.target.value })}
            aria-label="Attribute"
          >
            <option value="">No attribute limit</option>
            {attributes.map((a) => (
              <option key={a.id} value={a.id}>
                {a.label}
              </option>
            ))}
          </select>
          {value.attributeId && (
            <input
              aria-label="Attribute value"
              placeholder="equals…"
              value={value.attributeValue}
              onChange={(e) => set({ attributeValue: e.target.value })}
            />
          )}
        </label>
      )}
    </fieldset>
  );
}

function WordFrequencyPanel({
  projectId,
  codes,
  ...scopeProps
}: {
  projectId: number;
  codes: Code[];
  sets: ItemSet[];
  cases: Case[];
  classifications: Classification[];
}) {
  const [scope, setScope] = useState<ScopeState>(EMPTY_SCOPE);
  const [codeId, setCodeId] = useState("");
  const [minLength, setMinLength] = useState(3);
  const [limit, setLimit] = useState(50);
  const [excludeCommon, setExcludeCommon] = useState(true);
  const [extraStop, setExtraStop] = useState("");
  const [result, setResult] = useState<WordFrequencyResult | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tree = useMemo(() => flattenTree(codes), [codes]);

  const run = async (e: FormEvent) => {
    e.preventDefault();
    setRunning(true);
    setError(null);
    try {
      setResult(
        await queriesApi.wordFrequency(projectId, {
          ...toScope(scope),
          code_id: codeId ? Number(codeId) : undefined,
          min_length: minLength,
          limit,
          exclude_stop_words: excludeCommon,
          extra_stop_words: extraStop
            .split(/[,\s]+/)
            .map((w) => w.trim())
            .filter(Boolean),
        }),
      );
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setRunning(false);
    }
  };

  return (
    <form className="query-form" onSubmit={run} aria-label="Word frequency query">
      <ScopeFields value={scope} onChange={setScope} {...scopeProps} />
      <fieldset className="query-options">
        <legend>Options</legend>
        <label>
          Only text coded at
          <select value={codeId} onChange={(e) => setCodeId(e.target.value)}>
            <option value="">Any text</option>
            {tree.map(({ item, depth }) => (
              <option key={item.id} value={item.id}>
                {"  ".repeat(depth)}
                {item.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Shortest word
          <input
            type="number"
            min={1}
            max={50}
            value={minLength}
            onChange={(e) => setMinLength(Number(e.target.value) || 1)}
          />
        </label>
        <label>
          Show top
          <input
            type="number"
            min={1}
            max={1000}
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value) || 1)}
          />
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={excludeCommon}
            onChange={(e) => setExcludeCommon(e.target.checked)}
          />
          Leave out common words (the, and, is…)
        </label>
        <label>
          Also leave out
          <input
            placeholder="e.g. interviewer, okay"
            value={extraStop}
            onChange={(e) => setExtraStop(e.target.value)}
          />
        </label>
      </fieldset>
      <button type="submit" disabled={running}>
        {running ? "Running…" : "Run query"}
      </button>
      {error && <p className="error">{error}</p>}
      {result && <WordFrequencyResults result={result} />}
    </form>
  );
}

function WordFrequencyResults({ result }: { result: WordFrequencyResult }) {
  if (result.words.length === 0) return <p>No words found.</p>;
  return (
    <div className="query-results">
      <p className="hint">
        {result.total_words.toLocaleString()} words counted in {result.document_count}{" "}
        {result.document_count === 1 ? "file" : "files"}.
      </p>
      <WordCloud words={result.words} />
      <table className="word-table">
        <thead>
          <tr>
            <th>Word</th>
            <th>Count</th>
            <th>Share of words</th>
            <th>Files</th>
          </tr>
        </thead>
        <tbody>
          {result.words.map((w) => (
            <tr key={w.word}>
              <td>{w.word}</td>
              <td>{w.count}</td>
              <td>{w.percentage.toFixed(2)}%</td>
              <td>{w.document_count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function WordCloud({ words }: { words: WordCount[] }) {
  const max = Math.max(...words.map((w) => w.count));
  const min = Math.min(...words.map((w) => w.count));
  const sorted = [...words].sort((a, b) => a.word.localeCompare(b.word));
  return (
    <div className="word-cloud" aria-label="Word cloud">
      {sorted.map((w) => {
        // Square root keeps very frequent words from drowning out the rest.
        const t = max === min ? 1 : Math.sqrt((w.count - min) / (max - min));
        return (
          <span
            key={w.word}
            title={`${w.word}: ${w.count}`}
            style={{
              fontSize: `${Math.round(13 + t * 27)}px`,
              opacity: 0.6 + t * 0.4,
            }}
          >
            {w.word}
          </span>
        );
      })}
    </div>
  );
}

type Role = "" | "all" | "any" | "none";

function CodingQueryPanel({
  projectId,
  codes,
  onCodesChanged,
  onOpenDocument,
  ...scopeProps
}: {
  projectId: number;
  codes: Code[];
  onCodesChanged: () => void;
  onOpenDocument: (id: number) => void;
  sets: ItemSet[];
  cases: Case[];
  classifications: Classification[];
}) {
  const [scope, setScope] = useState<ScopeState>(EMPTY_SCOPE);
  const [roles, setRoles] = useState<Record<number, Role>>({});
  const [includeSubcodes, setIncludeSubcodes] = useState(true);
  const [result, setResult] = useState<CodingQueryResult | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveName, setSaveName] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const tree = useMemo(() => flattenTree(codes), [codes]);

  const pick = (role: Role) =>
    Object.entries(roles)
      .filter(([, r]) => r === role)
      .map(([id]) => Number(id));

  const run = async (e: FormEvent) => {
    e.preventDefault();
    setRunning(true);
    setError(null);
    setSaved(null);
    try {
      setResult(
        await queriesApi.coding(projectId, {
          ...toScope(scope),
          all_of: pick("all"),
          any_of: pick("any"),
          none_of: pick("none"),
          include_subcodes: includeSubcodes,
        }),
      );
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setRunning(false);
    }
  };

  const saveAsCode = async () => {
    if (!result || !saveName.trim()) return;
    setError(null);
    try {
      const code = await codesApi.create(projectId, { name: saveName.trim() });
      for (const p of result.passages) {
        await codingApi.code(p.document_id, code.id, p.start, p.end);
      }
      const n = result.passage_count;
      setSaved(`Saved ${n} ${n === 1 ? "passage" : "passages"} to the code “${code.name}”.`);
      setSaveName("");
      onCodesChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  if (codes.length === 0) return <p>Create and apply some codes first, then come back here.</p>;

  return (
    <form className="query-form" onSubmit={run} aria-label="Coding query">
      <fieldset className="query-codes">
        <legend>Find text coded at</legend>
        <p className="hint">
          “All of” needs every chosen code on the same text. “Any of” needs at least one. “None of”
          removes text coded at that code.
        </p>
        <table>
          <tbody>
            {tree.map(({ item, depth }) => (
              <tr key={item.id}>
                <td style={{ paddingLeft: 6 + depth * 18 }}>
                  <span className="swatch" style={{ background: item.color }} /> {item.name}
                </td>
                <td>
                  <select
                    aria-label={`Use of ${item.name}`}
                    value={roles[item.id] ?? ""}
                    onChange={(e) => setRoles({ ...roles, [item.id]: e.target.value as Role })}
                  >
                    <option value="">Not used</option>
                    <option value="all">All of</option>
                    <option value="any">Any of</option>
                    <option value="none">None of</option>
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <label className="check">
          <input
            type="checkbox"
            checked={includeSubcodes}
            onChange={(e) => setIncludeSubcodes(e.target.checked)}
          />
          Include text coded at subcodes
        </label>
      </fieldset>
      <ScopeFields value={scope} onChange={setScope} {...scopeProps} />
      <button type="submit" disabled={running}>
        {running ? "Running…" : "Run query"}
      </button>
      {error && <p className="error">{error}</p>}
      {result && (
        <div className="query-results">
          <p className="hint">
            {result.passage_count} {result.passage_count === 1 ? "passage" : "passages"} in{" "}
            {result.document_count} {result.document_count === 1 ? "file" : "files"}.
          </p>
          <ul className="passages">
            {result.passages.map((p) => (
              <li key={`${p.document_id}-${p.start}`}>
                <button
                  type="button"
                  className="link"
                  onClick={() => onOpenDocument(p.document_id)}
                >
                  {p.document_name}
                </button>
                <blockquote>
                  {p.text}
                  {p.truncated && "…"}
                </blockquote>
              </li>
            ))}
          </ul>
          {result.passage_count > 0 && (
            <div className="save-results">
              <input
                aria-label="New code name"
                placeholder="New code name"
                value={saveName}
                onChange={(e) => setSaveName(e.target.value)}
              />
              <button type="button" onClick={saveAsCode} disabled={!saveName.trim()}>
                Save results as a code
              </button>
            </div>
          )}
          {saved && <p className="hint">{saved}</p>}
        </div>
      )}
    </form>
  );
}
