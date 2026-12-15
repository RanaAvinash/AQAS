import { useMemo, useState } from "react";
import { Code } from "./api";
import { CheckList } from "./QueryScope";
import { flattenTree } from "./text";

/** Download links for the project's reports. Files are built by the server on request. */
export default function ReportsView({ projectId, codes }: { projectId: number; codes: Code[] }) {
  const tree = useMemo(() => flattenTree(codes), [codes]);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const base = `/api/projects/${projectId}/reports`;
  const codeQuery = tree
    .filter(({ item }) => selected.has(item.id))
    .map(({ item }) => `&code_id=${item.id}`)
    .join("");

  return (
    <section className="reports" aria-label="Reports">
      <h2>Reports</h2>
      <p className="hint">
        Word files open in Word, Google Docs or LibreOffice. CSV files open in any spreadsheet.
      </p>

      <div className="chart-card">
        <h3>Codebook</h3>
        <p className="hint">
          Every code with its description, place in the hierarchy, number of coded passages and
          files, and code memos.
        </p>
        <div className="downloads">
          <a className="button" href={`${base}/codebook?format=docx`} download>
            Download Word
          </a>
          <a className="button" href={`${base}/codebook?format=csv`} download>
            Download CSV
          </a>
        </div>
      </div>

      <div className="chart-card">
        <h3>Coding report</h3>
        <p className="hint">
          The text coded at each code, grouped by file, with who coded it. Choose codes, or leave
          them all unticked to include every code.
        </p>
        {tree.length > 0 && (
          <CheckList
            name="Report code"
            items={tree.map(({ item, depth }) => ({ id: item.id, name: item.name, depth }))}
            selected={selected}
            onChange={setSelected}
          />
        )}
        <div className="downloads">
          <a className="button" href={`${base}/coding?format=docx${codeQuery}`} download>
            Download Word
          </a>
          <a className="button" href={`${base}/coding?format=csv${codeQuery}`} download>
            Download CSV
          </a>
          <span className="hint">
            {selected.size === 0
              ? "All codes"
              : `${selected.size} ${selected.size === 1 ? "code" : "codes"}`}
          </span>
        </div>
      </div>

      <div className="chart-card">
        <h3>Cases and attributes</h3>
        <p className="hint">
          One row per case with its classification, attribute values, linked files and number of
          coded passages.
        </p>
        <div className="downloads">
          <a className="button" href={`${base}/cases`} download>
            Download CSV
          </a>
        </div>
      </div>
    </section>
  );
}
