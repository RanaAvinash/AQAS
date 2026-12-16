import { useState } from "react";
import { aiApi, CodebookProposal } from "./api";
import { useAiAvailable } from "./useAiAvailable";

const key = (p: CodebookProposal) => `${p.action}-${p.code_id}-${p.target_code_id ?? ""}`;

function describe(p: CodebookProposal): string {
  if (p.action === "describe") return `Describe “${p.code_name}”`;
  if (p.action === "rename") return `Rename “${p.code_name}” to “${p.new_name}”`;
  return `Merge “${p.code_name}” into “${p.target_code_name}”`;
}

/**
 * AI review of the whole codebook: proposed descriptions, clearer names and merges,
 * each applied or dismissed by the researcher. Hidden when AI is switched off.
 */
export default function CodebookReview({
  projectId,
  onChanged,
}: {
  projectId: number;
  onChanged: () => void;
}) {
  const available = useAiAvailable();
  const [proposals, setProposals] = useState<CodebookProposal[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!available) return null;

  const review = async () => {
    setBusy(true);
    setError(null);
    try {
      setProposals(await aiApi.reviewCodebook(projectId));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const drop = (p: CodebookProposal, applied: boolean) =>
    setProposals((list) =>
      (list ?? []).filter(
        (x) =>
          x !== p &&
          // A merged code no longer exists, so drop other proposals about it.
          !(applied && p.action === "merge" && x.code_id === p.code_id),
      ),
    );

  const apply = async (p: CodebookProposal) => {
    setError(null);
    try {
      await aiApi.applyProposal(projectId, p);
      drop(p, true);
      onChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <section className="ai-panel" aria-label="AI codebook review">
      <div className="ai-head">
        <strong>Codebook review</strong>
        <span className="ai-badge">AI</span>
        <button type="button" disabled={busy} onClick={review}>
          {busy ? "Reviewing…" : proposals ? "Review again" : "Review codebook"}
        </button>
      </div>
      <p className="hint">
        Sends code names, descriptions and up to three short coded passages per code to Claude
        (Anthropic). Nothing changes until you apply a proposal.
      </p>
      {error && <p className="error">{error}</p>}
      {proposals && proposals.length === 0 && <p className="hint">No changes proposed.</p>}
      {proposals && proposals.length > 0 && (
        <ul className="ai-proposals">
          {proposals.map((p) => (
            <li key={key(p)}>
              <div className="ai-suggestion-code">{describe(p)}</div>
              {p.description && <blockquote>{p.description}</blockquote>}
              <p className="hint">{p.rationale}</p>
              <div className="ai-decide">
                <button type="button" aria-label={`Apply: ${describe(p)}`} onClick={() => apply(p)}>
                  Apply
                </button>
                <button
                  type="button"
                  aria-label={`Dismiss: ${describe(p)}`}
                  onClick={() => drop(p, false)}
                >
                  Dismiss
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
