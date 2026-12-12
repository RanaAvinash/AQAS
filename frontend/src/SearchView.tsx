import { useEffect, useState } from "react";
import { SearchResults, searchApi } from "./api";

const TYPE_LABEL = { code: "Code", case: "Case", memo: "Memo", annotation: "Annotation" };

export type SearchTarget =
  | { type: "document"; id: number }
  | { type: "code"; id: number }
  | { type: "case"; id: number }
  | { type: "memo"; id: number };

export default function SearchView({
  projectId,
  query,
  onOpen,
}: {
  projectId: number;
  query: string;
  onOpen: (target: SearchTarget) => void;
}) {
  const [results, setResults] = useState<SearchResults | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    setResults(null);
    searchApi
      .search(projectId, query)
      .then((r) => current && setResults(r))
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [projectId, query]);

  if (error) return <p className="error">{error}</p>;
  if (!results) return <p>Searching…</p>;
  const total = results.documents.length + results.items.length;

  return (
    <section className="search-results" aria-label="Search results">
      <h2>Results for “{results.query}”</h2>
      {total === 0 && <p>Nothing found.</p>}
      {results.documents.length > 0 && (
        <>
          <h3>In files</h3>
          {results.documents.map((d) => (
            <div key={d.id} className="search-doc">
              <button
                type="button"
                className="link"
                onClick={() => onOpen({ type: "document", id: d.id })}
              >
                {d.name}
              </button>{" "}
              <span className="hint">
                {d.hit_count} {d.hit_count === 1 ? "match" : "matches"}
              </span>
              <ul>
                {d.hits.map((h) => (
                  <li key={h.start}>
                    {h.before}
                    <mark>{h.match}</mark>
                    {h.after}
                  </li>
                ))}
              </ul>
              {d.hit_count > d.hits.length && (
                <p className="hint">Showing the first {d.hits.length}.</p>
              )}
            </div>
          ))}
        </>
      )}
      {results.items.length > 0 && (
        <>
          <h3>In codes, cases, memos and annotations</h3>
          <ul className="search-items">
            {results.items.map((i) => (
              <li key={`${i.type}-${i.id}`}>
                <span className="tag">{TYPE_LABEL[i.type]}</span>
                <button
                  type="button"
                  className="link"
                  onClick={() =>
                    onOpen(
                      i.type === "annotation"
                        ? { type: "document", id: i.document_id! }
                        : { type: i.type, id: i.id },
                    )
                  }
                >
                  {i.name}
                </button>
                {i.snippet && <span className="hint"> {i.snippet}</span>}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
