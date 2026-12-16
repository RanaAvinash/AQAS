import { useEffect, useMemo, useState } from "react";
import { AiEvent, aiApi, Code } from "./api";
import { CheckList } from "./QueryScope";
import { flattenTree } from "./text";

/** Server times are UTC; SQLite returns them without a zone. */
const utc = (iso: string) => new Date(/(Z|[+-]\d\d:\d\d)$/.test(iso) ? iso : `${iso}Z`);

/** Download links for the project's reports. Files are built by the server on request. */
export default function ReportsView({ projectId, codes }: { projectId: number; codes: Code[] }) {
  const tree = useMemo(() => flattenTree(codes), [codes]);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [aiEvents, setAiEvents] = useState<AiEvent[]>([]);

  useEffect(() => {
    let current = true;
    aiApi
      .audit(projectId)
      .then((events) => current && setAiEvents(events))
      .catch(() => current && setAiEvents([]));
    return () => {
      current = false;
    };
  }, [projectId]);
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

      <div className="chart-card">
        <h3>Project for other QDA software</h3>
        <p className="hint">
          The whole project as a REFI-QDA .qdpx file: files, codes, coding with coder names, cases
          and attributes, memos, annotations, sets and see-also links. Other qualitative analysis
          programs that support REFI-QDA can open it, and AQAS can import it again.
        </p>
        <div className="downloads">
          <a className="button" href={`/api/projects/${projectId}/export/qdpx`} download>
            Download .qdpx
          </a>
        </div>
      </div>

      <div className="chart-card">
        <h3>AI audit log</h3>
        <p className="hint">
          Every time AI was used: summaries, suggestions, sentiment, codebook reviews, and which
          suggestions were accepted or rejected, with the model and time.
        </p>
        {aiEvents.length === 0 ? (
          <p className="hint">No AI activity in this project.</p>
        ) : (
          <table className="ai-log">
            <caption className="hint">Latest {Math.min(aiEvents.length, 10)}</caption>
            <thead>
              <tr>
                <th>When</th>
                <th>File</th>
                <th>What</th>
              </tr>
            </thead>
            <tbody>
              {aiEvents.slice(0, 10).map((e) => (
                <tr key={e.id}>
                  <td>{utc(e.created_at).toLocaleString()}</td>
                  <td>{e.document_name || "—"}</td>
                  <td>{e.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="downloads">
          <a className="button" href={`${base}/ai-audit`} download>
            Download CSV
          </a>
        </div>
      </div>
    </section>
  );
}
