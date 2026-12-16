import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import AiPanel from "./AiPanel";
import { DocumentFull } from "./api";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

const DOC: DocumentFull = {
  id: 7,
  project_id: 1,
  name: "fg1.txt",
  kind: "txt",
  size_bytes: 10,
  created_at: "2026-12-15T00:00:00Z",
  content: "I sleep badly. The team pulls together.",
};

const suggestion = (
  id: number,
  code_name: string,
  text: string,
  is_new_code = false,
  kind: "codes" | "sentiment" = "codes",
) => ({
  id,
  kind,
  document_id: 7,
  code_id: is_new_code ? null : 3,
  code_name,
  is_new_code,
  start: 0,
  end: text.length,
  text,
  rationale: "Fits the code.",
  status: "pending",
  model: "claude-opus-5-5",
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stub(
  aiAvailable: boolean,
  handler: (url: string, method: string) => Response | undefined,
) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push(`${method} ${url}`);
      if (url === "/api/health")
        return json({ status: "ok", version: "0.1.0", database: true, ai_available: aiAvailable });
      return handler(url, method) ?? json({ detail: "unexpected" }, 500);
    }),
  );
  return calls;
}

describe("AiPanel", () => {
  it("stays hidden when AI is off", async () => {
    const calls = stub(false, () => undefined);
    const { container } = render(<AiPanel doc={DOC} onCoded={vi.fn()} />);
    await waitFor(() => expect(calls).toContain("GET /api/health"));
    expect(container.textContent).toBe("");
    expect(calls).toEqual(["GET /api/health"]);
  });

  it("summarises, suggests, accepts and rejects", async () => {
    let pending = [
      suggestion(1, "Sleep", "I sleep badly."),
      suggestion(2, "Teamwork", "The team pulls together.", true),
    ];
    const calls = stub(true, (url, method) => {
      if (url === "/api/documents/7/ai/summary" && method === "GET") return json(null);
      if (url === "/api/documents/7/ai/suggestions" && method === "GET") return json(pending);
      if (url === "/api/documents/7/ai/summary")
        return json({
          summary: "Nurses talk about sleep.",
          key_points: ["Sleep is poor"],
          model: "claude-opus-5-5",
          created_at: "2026-12-15T00:00:00Z",
        });
      if (url === "/api/suggestions/1/accept") {
        pending = pending.filter((s) => s.id !== 1);
        return json({
          suggestion: { ...suggestion(1, "Sleep", "I sleep badly."), status: "accepted" },
          references: [{ id: 5, code_id: 3, document_id: 7, start: 0, end: 14, created_by: "ai" }],
        });
      }
      if (url === "/api/suggestions/2/reject")
        return json({ ...suggestion(2, "Teamwork", "x", true), status: "rejected" });
      return undefined;
    });
    const onCoded = vi.fn();
    render(<AiPanel doc={DOC} onCoded={onCoded} />);

    // Pending suggestions open the panel on load.
    expect(await screen.findByText("Suggested coding (2)")).toBeInTheDocument();
    expect(screen.getByText("new code")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Summarise"));
    expect(await screen.findByText("Nurses talk about sleep.")).toBeInTheDocument();
    expect(screen.getByText("Sleep is poor")).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Accept Sleep: I sleep badly."));
    await waitFor(() => expect(onCoded).toHaveBeenCalled());
    expect(onCoded.mock.calls[0][0][0].created_by).toBe("ai");
    expect(await screen.findByText("Suggested coding (1)")).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Reject Teamwork: The team pulls together."));
    await waitFor(() => expect(screen.queryByText(/Suggested coding/)).toBeNull());
    expect(calls).toContain("POST /api/suggestions/2/reject");
  });

  it("asks for suggestions with or without new codes and shows errors", async () => {
    const calls: { url: string; body: unknown }[] = [];
    stub(true, (url, method) => {
      if (method === "GET") return json(url.endsWith("summary") ? null : []);
      calls.push({ url, body: null });
      return json({ detail: "The Claude API is busy (rate limited). Try again shortly." }, 502);
    });
    render(<AiPanel doc={DOC} onCoded={vi.fn()} />);
    fireEvent.click(await screen.findByText("▸ AI assistant"));
    fireEvent.click(screen.getByLabelText("Allow new codes"));
    fireEvent.click(screen.getByText("Suggest coding"));
    expect(await screen.findByText(/rate limited/)).toBeInTheDocument();
  });

  it("rates sentiment and accepts all of it, keeping thematic suggestions", async () => {
    const calls = stub(true, (url, method) => {
      if (url === "/api/documents/7/ai/summary") return json(null);
      if (url === "/api/documents/7/ai/suggestions" && method === "GET")
        return json([suggestion(1, "Sleep", "I sleep badly.")]);
      if (url === "/api/documents/7/ai/sentiment")
        return json([
          suggestion(4, "Very negative", "I sleep badly.", true, "sentiment"),
          suggestion(5, "Moderately positive", "The team pulls together.", true, "sentiment"),
        ]);
      if (url === "/api/documents/7/ai/suggestions/accept-all")
        return json({
          accepted: 2,
          references: [{ id: 9, code_id: 8, document_id: 7, start: 0, end: 14, created_by: "ai" }],
        });
      return undefined;
    });
    const onCoded = vi.fn();
    render(<AiPanel doc={DOC} onCoded={onCoded} />);
    expect(await screen.findByText("Suggested coding (1)")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Rate sentiment"));
    expect(await screen.findByText("Sentiment (2)")).toBeInTheDocument();
    expect(
      screen.getByLabelText("Accept Sentiment: Very negative: I sleep badly."),
    ).toBeInTheDocument();
    expect(screen.getByText("Suggested coding (1)")).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Accept all sentiment"));
    await waitFor(() => expect(onCoded).toHaveBeenCalled());
    await waitFor(() => expect(screen.queryByText(/Sentiment \(/)).toBeNull());
    expect(screen.getByText("Suggested coding (1)")).toBeInTheDocument();
    expect(calls).toContain("POST /api/documents/7/ai/suggestions/accept-all");
  });
});
