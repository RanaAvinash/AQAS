import { useEffect, useMemo, useState } from "react";
import { Code, CodeSummary, FileCoverage, queriesApi } from "./api";
import { EMPTY_SCOPE, ScopeFields, ScopeState, toScope, useScopeData } from "./QueryScope";
import { flattenTree } from "./text";

/** One hue for magnitude: every bar is the same series, so colour carries no identity. */
const BAR = "#257de0";

type CodeMetric = "references" | "documents" | "characters";
const CODE_METRICS: [CodeMetric, string][] = [
  ["references", "Coded passages"],
  ["documents", "Files"],
  ["characters", "Characters coded"],
];

export interface Bar {
  key: string;
  label: string;
  value: number;
  valueLabel: string;
  /** Extra lines for the tooltip and table. */
  details: string[];
  depth?: number;
}

export default function ChartsView({
  projectId,
  codes,
  onOpenDocument,
}: {
  projectId: number;
  codes: Code[];
  onOpenDocument: (id: number) => void;
}) {
  const { scopeProps, error: scopeError } = useScopeData(projectId);
  const [scope, setScope] = useState<ScopeState>(EMPTY_SCOPE);
  const [includeSubcodes, setIncludeSubcodes] = useState(false);
  const [summary, setSummary] = useState<CodeSummary[] | null>(null);
  const [metric, setMetric] = useState<CodeMetric>("references");
  const [order, setOrder] = useState<"ranked" | "codebook">("ranked");
  const [coverageCode, setCoverageCode] = useState("");
  const [coverage, setCoverage] = useState<FileCoverage[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const tree = useMemo(() => flattenTree(codes), [codes]);
  const scopeKey = JSON.stringify(toScope(scope));

  useEffect(() => {
    let current = true;
    queriesApi
      .codeSummary(projectId, { ...JSON.parse(scopeKey), include_subcodes: includeSubcodes })
      .then((s) => current && setSummary(s))
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [projectId, scopeKey, includeSubcodes, codes]);

  useEffect(() => {
    if (!coverageCode) {
      setCoverage(null);
      return;
    }
    let current = true;
    queriesApi
      .codeCoverage(projectId, {
        ...JSON.parse(scopeKey),
        code_id: Number(coverageCode),
        include_subcodes: true,
      })
      .then((c) => current && setCoverage(c))
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [projectId, scopeKey, coverageCode]);

  const codeBars: Bar[] = useMemo(() => {
    if (!summary) return [];
    const byId = new Map(summary.map((s) => [s.id, s]));
    const toBar = (s: CodeSummary, depth = 0): Bar => ({
      key: String(s.id),
      label: s.name,
      value: s[metric],
      valueLabel: s[metric].toLocaleString(),
      details: [
        `${s.references} coded ${s.references === 1 ? "passage" : "passages"}`,
        `${s.documents} ${s.documents === 1 ? "file" : "files"}`,
        `${s.characters.toLocaleString()} characters`,
      ],
      depth,
    });
    if (order === "codebook") {
      return tree.flatMap(({ item, depth }) => {
        const s = byId.get(item.id);
        return s ? [toBar(s, depth)] : [];
      });
    }
    return [...summary]
      .sort((a, b) => b[metric] - a[metric] || a.name.localeCompare(b.name))
      .map((s) => toBar(s));
  }, [summary, metric, order, tree]);

  const coverageBars: Bar[] = useMemo(
    () =>
      [...(coverage ?? [])]
        .sort((a, b) => b.coverage - a.coverage || a.document_name.localeCompare(b.document_name))
        .map((f) => ({
          key: String(f.document_id),
          label: f.document_name,
          value: f.coverage,
          valueLabel: `${f.coverage.toFixed(1)}%`,
          details: [
            `${f.references} coded ${f.references === 1 ? "passage" : "passages"}`,
            `${f.characters.toLocaleString()} of ${f.length.toLocaleString()} characters`,
          ],
        })),
    [coverage],
  );

  if (codes.length === 0) return <p>Create and apply some codes first, then come back here.</p>;

  return (
    <section className="charts" aria-label="Charts">
      <h2>Charts</h2>
      {(error || scopeError) && <p className="error">{error || scopeError}</p>}
      <div className="chart-filters">
        <ScopeFields value={scope} onChange={setScope} {...scopeProps} />
      </div>

      <div className="chart-card">
        <div className="chart-head">
          <h3>Coding by code</h3>
          <label>
            Measure
            <select value={metric} onChange={(e) => setMetric(e.target.value as CodeMetric)}>
              {CODE_METRICS.map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Order
            <select
              value={order}
              onChange={(e) => setOrder(e.target.value as "ranked" | "codebook")}
            >
              <option value="ranked">Most first</option>
              <option value="codebook">Codebook order</option>
            </select>
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={includeSubcodes}
              onChange={(e) => setIncludeSubcodes(e.target.checked)}
            />
            Count subcodes in their parent
          </label>
        </div>
        {summary === null ? (
          <p className="hint">Loading…</p>
        ) : (
          <BarChart
            title="Coding by code"
            measure={CODE_METRICS.find(([id]) => id === metric)![1]}
            bars={codeBars}
          />
        )}
      </div>

      <div className="chart-card">
        <div className="chart-head">
          <h3>How much of each file a code covers</h3>
          <label>
            Code
            <select value={coverageCode} onChange={(e) => setCoverageCode(e.target.value)}>
              <option value="">Choose a code…</option>
              {tree.map(({ item, depth }) => (
                <option key={item.id} value={item.id}>
                  {" ".repeat(depth * 2)}
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {coverage && (
          <BarChart
            title="Coverage by file"
            measure="Share of file coded"
            bars={coverageBars}
            max={100}
            onSelect={(key) => onOpenDocument(Number(key))}
          />
        )}
        {!coverage && <p className="hint">Choose a code to see its coverage, subcodes included.</p>}
      </div>
    </section>
  );
}

/**
 * Horizontal bars on one baseline with the value beside each bar. Hover or focus a
 * row for details; "Show as table" gives the same numbers without hovering.
 */
export function BarChart({
  title,
  measure,
  bars,
  max,
  onSelect,
}: {
  title: string;
  measure: string;
  bars: Bar[];
  max?: number;
  onSelect?: (key: string) => void;
}) {
  const [asTable, setAsTable] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const top = max ?? Math.max(1, ...bars.map((b) => b.value));

  if (bars.length === 0) return <p className="hint">Nothing to show.</p>;

  return (
    <div className="bar-chart">
      <label className="check table-toggle">
        <input type="checkbox" checked={asTable} onChange={(e) => setAsTable(e.target.checked)} />
        Show as table
      </label>
      {asTable ? (
        <table className="word-table" aria-label={`${title} table`}>
          <thead>
            <tr>
              <th>Name</th>
              <th>{measure}</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            {bars.map((b) => (
              <tr key={b.key}>
                <td>{b.label}</td>
                <td>{b.valueLabel}</td>
                <td>{b.details.join(" · ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <ul className="bars" aria-label={title}>
          {bars.map((b) => {
            const ratio = top > 0 ? Math.min(1, b.value / top) : 0;
            const label = `${b.label}: ${b.valueLabel}`;
            return (
              <li
                key={b.key}
                className={hover === b.key ? "hovered" : undefined}
                tabIndex={0}
                aria-label={`${label}. ${b.details.join(", ")}`}
                onPointerEnter={() => setHover(b.key)}
                onPointerLeave={() => setHover(null)}
                onFocus={() => setHover(b.key)}
                onBlur={() => setHover(null)}
                onClick={onSelect ? () => onSelect(b.key) : undefined}
                onKeyDown={(e) => onSelect && e.key === "Enter" && onSelect(b.key)}
                style={{ cursor: onSelect ? "pointer" : undefined }}
              >
                <span className="bar-label" style={{ paddingLeft: (b.depth ?? 0) * 14 }}>
                  {b.label}
                </span>
                <span className="bar-track">
                  {b.value > 0 && (
                    <span
                      className="bar"
                      style={{
                        width: `calc((100% - 72px) * ${ratio.toFixed(4)})`,
                        background: BAR,
                      }}
                    />
                  )}
                  <span className="bar-value">{b.valueLabel}</span>
                </span>
                {hover === b.key && (
                  <span className="bar-tip" role="tooltip">
                    <strong>{b.valueLabel}</strong> {b.label}
                    {b.details.map((d) => (
                      <span key={d}>{d}</span>
                    ))}
                    {onSelect && <span className="hint">Select to open</span>}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
