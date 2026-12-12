import { FormEvent, useMemo, useState } from "react";
import {
  Case,
  Code,
  CodingQueryInput,
  CodingQueryResult,
  MatrixCell,
  MatrixColumnKind,
  MatrixResult,
  queriesApi,
  QueryScope,
} from "./api";
import { EMPTY_SCOPE, ScopeFields, ScopeProps, ScopeState, toScope } from "./QueryScope";
import { flattenTree } from "./text";

type Metric = keyof MatrixCell;

const METRICS: [Metric, string][] = [
  ["references", "Coded passages"],
  ["documents", "Files"],
  ["characters", "Characters"],
];

interface Opened {
  row: string;
  column: string;
  result: CodingQueryResult;
}

export default function MatrixPanel({
  projectId,
  codes,
  onOpenDocument,
  ...scopeProps
}: ScopeProps & {
  projectId: number;
  codes: Code[];
  onOpenDocument: (id: number) => void;
}) {
  const { cases, classifications } = scopeProps;
  const [scope, setScope] = useState<ScopeState>(EMPTY_SCOPE);
  const [rows, setRows] = useState<Set<number>>(new Set());
  const [kind, setKind] = useState<MatrixColumnKind>("cases");
  const [columnIds, setColumnIds] = useState<Set<number>>(new Set());
  const [attributeId, setAttributeId] = useState("");
  const [includeSubcodes, setIncludeSubcodes] = useState(true);
  const [metric, setMetric] = useState<Metric>("references");
  const [result, setResult] = useState<MatrixResult | null>(null);
  const [ran, setRan] = useState<{ scope: QueryScope; kind: MatrixColumnKind; attr: string }>();
  const [opened, setOpened] = useState<Opened | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tree = useMemo(() => flattenTree(codes), [codes]);
  const attributes = classifications.flatMap((k) =>
    k.attributes.map((a) => ({ id: a.id, label: `${k.name}: ${a.name}` })),
  );

  const changeKind = (k: MatrixColumnKind) => {
    setKind(k);
    setColumnIds(new Set());
  };

  const run = async (e: FormEvent) => {
    e.preventDefault();
    setRunning(true);
    setError(null);
    setOpened(null);
    const s = toScope(scope);
    try {
      setResult(
        await queriesApi.matrix(projectId, {
          ...s,
          rows: tree.map((n) => n.item.id).filter((id) => rows.has(id)),
          column_kind: kind,
          column_ids: kind === "attribute" ? [] : [...columnIds],
          column_attribute_id: kind === "attribute" ? Number(attributeId) : undefined,
          include_subcodes: includeSubcodes,
        }),
      );
      setRan({ scope: s, kind, attr: attributeId });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setRunning(false);
    }
  };

  const openCell = async (r: number, c: number) => {
    if (!result || !ran) return;
    const row = result.rows[r];
    const column = result.columns[c];
    const input: CodingQueryInput = {
      ...ran.scope,
      all_of: [row.id],
      any_of: [],
      none_of: [],
      include_subcodes: includeSubcodes,
    };
    if (ran.kind === "codes") {
      input.all_of = [row.id, column.id!];
    } else {
      const wanted =
        ran.kind === "cases"
          ? [column.id!]
          : casesWithValue(cases, Number(ran.attr), column.value ?? "");
      const allowed = ran.scope.case_ids;
      input.case_ids = allowed ? wanted.filter((id) => allowed.includes(id)) : wanted;
    }
    setError(null);
    try {
      const found = await queriesApi.coding(projectId, input);
      setOpened({ row: row.label, column: column.label, result: found });
    } catch (err) {
      setError((err as Error).message);
    }
  };

  if (codes.length === 0) return <p>Create and apply some codes first, then come back here.</p>;

  const max = result ? Math.max(1, ...result.cells.flat().map((cell) => cell[metric])) : 1;
  const columnChoices: { id: number; name: string; depth: number }[] =
    kind === "codes"
      ? tree.map(({ item, depth }) => ({ id: item.id, name: item.name, depth }))
      : cases.map((c) => ({ id: c.id, name: c.name, depth: 0 }));
  const ready = rows.size > 0 && (kind === "attribute" ? attributeId !== "" : columnIds.size > 0);

  return (
    <form className="query-form" onSubmit={run} aria-label="Matrix query">
      <div className="matrix-setup">
        <fieldset>
          <legend>Rows: codes</legend>
          <CheckList
            name="Row"
            items={tree.map(({ item, depth }) => ({ id: item.id, name: item.name, depth }))}
            selected={rows}
            onChange={setRows}
          />
        </fieldset>
        <fieldset>
          <legend>Columns</legend>
          <select
            aria-label="Column type"
            value={kind}
            onChange={(e) => changeKind(e.target.value as MatrixColumnKind)}
          >
            <option value="cases">Cases</option>
            <option value="attribute" disabled={attributes.length === 0}>
              Values of an attribute
            </option>
            <option value="codes">Codes</option>
          </select>
          {kind === "attribute" ? (
            <select
              aria-label="Column attribute"
              value={attributeId}
              onChange={(e) => setAttributeId(e.target.value)}
            >
              <option value="">Choose an attribute…</option>
              {attributes.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.label}
                </option>
              ))}
            </select>
          ) : columnChoices.length === 0 ? (
            <p className="hint">No cases yet.</p>
          ) : (
            <CheckList
              name="Column"
              items={columnChoices}
              selected={columnIds}
              onChange={setColumnIds}
            />
          )}
        </fieldset>
      </div>
      <label className="check">
        <input
          type="checkbox"
          checked={includeSubcodes}
          onChange={(e) => setIncludeSubcodes(e.target.checked)}
        />
        Include text coded at subcodes
      </label>
      <ScopeFields value={scope} onChange={setScope} {...scopeProps} />
      <button type="submit" disabled={running || !ready}>
        {running ? "Running…" : "Run query"}
      </button>
      {error && <p className="error">{error}</p>}
      {result && (
        <div className="query-results">
          <div className="matrix-toolbar">
            <label>
              Show
              <select
                aria-label="Cell value"
                value={metric}
                onChange={(e) => setMetric(e.target.value as Metric)}
              >
                {METRICS.map(([id, label]) => (
                  <option key={id} value={id}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <button type="button" onClick={() => downloadCsv(result, metric)}>
              Export CSV
            </button>
            <span className="hint">Select a cell to see its passages.</span>
          </div>
          <div className="table-scroll">
            <table className="matrix" aria-label="Matrix results">
              <thead>
                <tr>
                  <th />
                  {result.columns.map((col, c) => (
                    <th key={c} scope="col">
                      {col.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.rows.map((row, r) => (
                  <tr key={row.id}>
                    <th scope="row">{row.label}</th>
                    {result.cells[r].map((cell, c) => {
                      const v = cell[metric];
                      const shade = v / max;
                      return (
                        <td key={c}>
                          <button
                            type="button"
                            aria-label={`${row.label} × ${result.columns[c].label}: ${v}`}
                            style={{
                              background: `rgba(36, 87, 143, ${(shade * 0.75).toFixed(3)})`,
                              color: shade > 0.5 ? "#fff" : "#1f2a37",
                            }}
                            onClick={() => openCell(r, c)}
                          >
                            {v.toLocaleString()}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {opened && (
            <div className="matrix-cell-passages">
              <h3>
                {opened.row} × {opened.column}
              </h3>
              {opened.result.passages.length === 0 && <p>No passages.</p>}
              <ul className="passages">
                {opened.result.passages.map((p) => (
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
            </div>
          )}
        </div>
      )}
    </form>
  );
}

function CheckList({
  name,
  items,
  selected,
  onChange,
}: {
  name: string;
  items: { id: number; name: string; depth: number }[];
  selected: Set<number>;
  onChange: (s: Set<number>) => void;
}) {
  const toggle = (id: number, on: boolean) => {
    const next = new Set(selected);
    if (on) next.add(id);
    else next.delete(id);
    onChange(next);
  };
  const all = items.length > 0 && items.every((i) => selected.has(i.id));
  return (
    <div className="check-list">
      <label className="check">
        <input
          type="checkbox"
          checked={all}
          onChange={(e) => onChange(new Set(e.target.checked ? items.map((i) => i.id) : []))}
        />
        Select all
      </label>
      {items.map((i) => (
        <label key={i.id} className="check" style={{ paddingLeft: i.depth * 18 }}>
          <input
            type="checkbox"
            aria-label={`${name}: ${i.name}`}
            checked={selected.has(i.id)}
            onChange={(e) => toggle(i.id, e.target.checked)}
          />
          {i.name}
        </label>
      ))}
    </div>
  );
}

function casesWithValue(cases: Case[], attributeId: number, value: string): number[] {
  const wanted = value.trim().toLowerCase();
  return cases
    .filter((c) => (c.values[String(attributeId)] ?? "").trim().toLowerCase() === wanted)
    .map((c) => c.id);
}

function csvCell(text: string | number): string {
  const s = String(text);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function matrixCsv(result: MatrixResult, metric: Metric): string {
  const header = ["", ...result.columns.map((c) => c.label)];
  const lines = result.rows.map((row, r) => [
    row.label,
    ...result.cells[r].map((cell) => cell[metric]),
  ]);
  return [header, ...lines].map((line) => line.map(csvCell).join(",")).join("\r\n") + "\r\n";
}

function downloadCsv(result: MatrixResult, metric: Metric) {
  const blob = new Blob([matrixCsv(result, metric)], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "matrix.csv";
  a.click();
  URL.revokeObjectURL(url);
}
