import { FormEvent, useEffect, useMemo, useState } from "react";
import { Code, Coder, ComparisonResult, ComparisonRow, DEFAULT_CODER, queriesApi } from "./api";
import { CheckList, EMPTY_SCOPE, ScopeFields, ScopeProps, ScopeState, toScope } from "./QueryScope";
import { flattenTree } from "./text";

const coderLabel = (name: string) => (name === DEFAULT_CODER ? "Unnamed coder" : name);

/** A rough reading of kappa, after the common Landis and Koch style bands. */
export function kappaLabel(kappa: number): string {
  if (kappa < 0.4) return "poor";
  if (kappa < 0.75) return "fair to good";
  return "excellent";
}

export default function ComparisonPanel({
  projectId,
  codes,
  ...scopeProps
}: ScopeProps & { projectId: number; codes: Code[] }) {
  const [coders, setCoders] = useState<Coder[]>([]);
  const [coderA, setCoderA] = useState("");
  const [coderB, setCoderB] = useState("");
  const [codeIds, setCodeIds] = useState<Set<number>>(new Set());
  const [scope, setScope] = useState<ScopeState>(EMPTY_SCOPE);
  const [showFiles, setShowFiles] = useState(false);
  const [result, setResult] = useState<ComparisonResult | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tree = useMemo(() => flattenTree(codes), [codes]);

  useEffect(() => {
    let current = true;
    queriesApi
      .coders(projectId)
      .then((list) => {
        if (!current) return;
        setCoders(list);
        setCoderA(list[0]?.name ?? "");
        setCoderB(list[1]?.name ?? "");
      })
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [projectId]);

  const run = async (e: FormEvent) => {
    e.preventDefault();
    setRunning(true);
    setError(null);
    try {
      setResult(
        await queriesApi.comparison(projectId, {
          ...toScope(scope),
          coder_a: coderA,
          coder_b: coderB,
          code_ids: tree.map((n) => n.item.id).filter((id) => codeIds.has(id)),
        }),
      );
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setRunning(false);
    }
  };

  if (coders.length < 2) {
    return (
      <p>
        Coding comparison needs coding from two people. Each person sets their name under “Coding
        as” at the top of the page before coding, then their coding can be compared here.
      </p>
    );
  }

  const coderSelect = (label: string, value: string, onChange: (v: string) => void) => (
    <label>
      {label}
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
        {coders.map((c) => (
          <option key={c.name} value={c.name}>
            {coderLabel(c.name)} ({c.reference_count})
          </option>
        ))}
      </select>
    </label>
  );
  const rows = result?.rows.filter((r) => showFiles || r.document_id === null) ?? [];

  return (
    <form className="query-form" onSubmit={run} aria-label="Coding comparison">
      <div className="matrix-setup">
        <fieldset className="query-scope">
          <legend>Compare</legend>
          {coderSelect("Coder A", coderA, setCoderA)}
          {coderSelect("Coder B", coderB, setCoderB)}
          <p className="hint">
            Agreement is measured character by character. Kappa allows for agreement expected by
            chance: below 0.4 is poor, 0.4 to 0.75 fair to good, above 0.75 excellent.
          </p>
        </fieldset>
        <fieldset>
          <legend>Codes</legend>
          <CheckList
            name="Compare code"
            items={tree.map(({ item, depth }) => ({ id: item.id, name: item.name, depth }))}
            selected={codeIds}
            onChange={setCodeIds}
          />
        </fieldset>
      </div>
      <ScopeFields value={scope} onChange={setScope} {...scopeProps} />
      <button
        type="submit"
        disabled={running || codeIds.size === 0 || !coderA || !coderB || coderA === coderB}
      >
        {running ? "Running…" : "Run query"}
      </button>
      {coderA === coderB && <p className="hint">Choose two different coders.</p>}
      {error && <p className="error">{error}</p>}
      {result && (
        <div className="query-results">
          <div className="matrix-toolbar">
            <label className="check">
              <input
                type="checkbox"
                checked={showFiles}
                onChange={(e) => setShowFiles(e.target.checked)}
              />
              Show each file
            </label>
            <button type="button" onClick={() => downloadCsv(result)}>
              Export CSV
            </button>
          </div>
          <div className="table-scroll">
            <table className="comparison" aria-label="Comparison results">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>File</th>
                  <th>Kappa</th>
                  <th>Agreement</th>
                  <th>Both coded</th>
                  <th>{coderLabel(result.coder_a)} only</th>
                  <th>{coderLabel(result.coder_b)} only</th>
                  <th>Neither</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr
                    key={`${r.code_id}-${r.document_id}`}
                    className={r.document_id === null ? "summary" : undefined}
                  >
                    <td>{r.document_id === null ? r.code_name : ""}</td>
                    <td>{r.document_name ?? "All files"}</td>
                    <td>
                      <span className={`kappa kappa-${kappaLabel(r.kappa).split(" ")[0]}`}>
                        {r.kappa.toFixed(2)}
                      </span>{" "}
                      <span className="hint">{kappaLabel(r.kappa)}</span>
                    </td>
                    <td>{r.agreement.toFixed(1)}%</td>
                    <td>{pct(r, r.both)}</td>
                    <td>{pct(r, r.a_only)}</td>
                    <td>{pct(r, r.b_only)}</td>
                    <td>{pct(r, r.neither)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </form>
  );
}

function pct(row: ComparisonRow, n: number): string {
  const total = row.both + row.a_only + row.b_only + row.neither;
  return total ? `${((100 * n) / total).toFixed(1)}%` : "–";
}

function csvCell(text: string | number): string {
  const s = String(text);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function comparisonCsv(result: ComparisonResult): string {
  const header = [
    "Code",
    "File",
    "Kappa",
    "Agreement %",
    "Both (chars)",
    `${result.coder_a} only (chars)`,
    `${result.coder_b} only (chars)`,
    "Neither (chars)",
  ];
  const lines = result.rows.map((r) => [
    r.code_name,
    r.document_name ?? "All files",
    r.kappa,
    r.agreement,
    r.both,
    r.a_only,
    r.b_only,
    r.neither,
  ]);
  return [header, ...lines].map((l) => l.map(csvCell).join(",")).join("\r\n") + "\r\n";
}

function downloadCsv(result: ComparisonResult) {
  const url = URL.createObjectURL(new Blob([comparisonCsv(result)], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "coding-comparison.csv";
  a.click();
  URL.revokeObjectURL(url);
}
