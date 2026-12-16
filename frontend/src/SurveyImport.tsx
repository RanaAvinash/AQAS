import { useState } from "react";
import { SurveyColumn, SurveyImportResult, SurveyRole, surveysApi } from "./api";

const ROLE_LABELS: Record<SurveyRole, string> = {
  id: "Respondent ID",
  attribute: "Attribute (closed question)",
  open: "Open question (becomes a file)",
  ignore: "Leave out",
};

/**
 * Import a spreadsheet of survey responses: each row is a respondent (a case), closed
 * questions become attributes and each open question becomes a file of answers.
 */
export default function SurveyImport({
  projectId,
  onImported,
}: {
  projectId: number;
  onImported: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [rows, setRows] = useState(0);
  const [columns, setColumns] = useState<SurveyColumn[]>([]);
  const [classification, setClassification] = useState("Survey respondent");
  const [prefix, setPrefix] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SurveyImportResult | null>(null);

  async function onFile(chosen: File | undefined) {
    if (!chosen) return;
    setError(null);
    setResult(null);
    setBusy(true);
    try {
      const preview = await surveysApi.preview(projectId, chosen);
      setFile(chosen);
      setRows(preview.rows);
      setColumns(preview.columns);
      const id = preview.columns.find((c) => c.role === "id");
      setPrefix(id && id.samples.every((s) => /^\d+$/.test(s)) ? "Respondent " : "");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function setRole(index: number, role: SurveyRole) {
    setColumns((cols) =>
      cols.map((c) => {
        if (c.index === index) return { ...c, role };
        // Only one respondent ID column.
        if (role === "id" && c.role === "id") return { ...c, role: "attribute" };
        return c;
      }),
    );
  }

  async function onImport() {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const roles = Object.fromEntries(columns.map((c) => [c.index, c.role]));
      const done = await surveysApi.import(projectId, file, {
        roles,
        classification: classification.trim() || "Survey respondent",
        case_prefix: prefix,
      });
      setResult(done);
      setFile(null);
      setColumns([]);
      onImported();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const hasId = columns.some((c) => c.role === "id");
  const hasQuestion = columns.some((c) => c.role === "open" || c.role === "attribute");

  return (
    <section className="survey-import" aria-label="Import survey">
      <div className="survey-head">
        <label className="button">
          {busy && !file ? "Reading…" : "Import survey"}
          <input
            type="file"
            accept=".csv,.xlsx"
            hidden
            aria-label="Survey file"
            disabled={busy}
            onChange={(e) => {
              onFile(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </label>
        <span className="hint">CSV or Excel, one row per respondent.</span>
      </div>
      {error && <p className="error">{error}</p>}
      {result && (
        <div className="notice" role="status">
          <p>
            Imported {result.cases_created + result.cases_updated} respondents (
            {result.cases_created} new) under “{result.classification.name}”, and{" "}
            {result.documents.length} open{" "}
            {result.documents.length === 1 ? "question" : "questions"} as files.
          </p>
          {result.errors.length > 0 && (
            <ul>
              {result.errors.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      {file && columns.length > 0 && (
        <div className="survey-preview">
          <p className="hint">
            {file.name}: {rows} {rows === 1 ? "row" : "rows"}. Check what each column is.
          </p>
          <table>
            <thead>
              <tr>
                <th>Column</th>
                <th>Use as</th>
              </tr>
            </thead>
            <tbody>
              {columns.map((c) => (
                <tr key={c.index}>
                  <td>
                    <strong>{c.name}</strong>
                    <div className="hint">
                      {c.samples.length ? c.samples.join(" · ") : "(empty)"}
                    </div>
                  </td>
                  <td>
                    <select
                      aria-label={`Use of ${c.name}`}
                      value={c.role}
                      onChange={(e) => setRole(c.index, e.target.value as SurveyRole)}
                    >
                      {(Object.keys(ROLE_LABELS) as SurveyRole[]).map((r) => (
                        <option key={r} value={r}>
                          {ROLE_LABELS[r]}
                        </option>
                      ))}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="survey-options">
            <label>
              Classification
              <input value={classification} onChange={(e) => setClassification(e.target.value)} />
            </label>
            <label>
              Name prefix
              <input
                value={prefix}
                placeholder="e.g. Respondent "
                onChange={(e) => setPrefix(e.target.value)}
              />
            </label>
          </div>
          {!hasId && <p className="error">Choose the column that identifies each respondent.</p>}
          <div className="survey-actions">
            <button type="button" disabled={busy || !hasId || !hasQuestion} onClick={onImport}>
              {busy ? "Importing…" : "Import responses"}
            </button>
            <button
              type="button"
              onClick={() => {
                setFile(null);
                setColumns([]);
              }}
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
