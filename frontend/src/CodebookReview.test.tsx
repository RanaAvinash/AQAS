import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import CodebookReview from "./CodebookReview";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

const proposal = (over: Record<string, unknown>) => ({
  code_id: 1,
  code_name: "Teamwrk",
  target_code_id: null,
  target_code_name: null,
  new_name: null,
  description: null,
  rationale: "Clearer.",
  ...over,
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("CodebookReview", () => {
  it("is hidden when AI is off", async () => {
    const fetch = vi.fn(async () =>
      json({ status: "ok", version: "0.1.0", database: true, ai_available: false }),
    );
    vi.stubGlobal("fetch", fetch);
    const { container } = render(<CodebookReview projectId={3} onChanged={vi.fn()} />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it("reviews the codebook, applies and dismisses proposals", async () => {
    const calls: { url: string; body: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, body: init?.body ? JSON.parse(init.body as string) : null });
        if (url === "/api/health")
          return json({ status: "ok", version: "0.1.0", database: true, ai_available: true });
        if (url.endsWith("/codebook-review"))
          return json([
            proposal({ action: "rename", new_name: "Teamwork" }),
            proposal({
              action: "merge",
              code_id: 2,
              code_name: "Team work",
              target_code_id: 1,
              target_code_name: "Teamwrk",
            }),
            proposal({
              action: "describe",
              code_id: 2,
              code_name: "Team work",
              description: "Colleagues helping each other.",
            }),
            proposal({ action: "describe", code_id: 4, code_name: "Pay", description: "Money." }),
          ]);
        if (url.endsWith("/apply")) return json({ id: 1, name: "Teamwork" });
        return json({ detail: "unexpected" }, 500);
      }),
    );
    const onChanged = vi.fn();
    render(<CodebookReview projectId={3} onChanged={onChanged} />);
    fireEvent.click(await screen.findByText("Review codebook"));
    expect(await screen.findByText("Rename “Teamwrk” to “Teamwork”")).toBeInTheDocument();
    expect(screen.getByText("Colleagues helping each other.")).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Apply: Merge “Team work” into “Teamwrk”"));
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    // The merged code's other proposal goes away with it.
    expect(screen.queryByText("Colleagues helping each other.")).toBeNull();
    const applied = calls.find((c) => c.url === "/api/projects/3/ai/codebook-review/apply");
    expect(applied?.body).toMatchObject({ action: "merge", code_id: 2, target_code_id: 1 });

    fireEvent.click(screen.getByLabelText("Dismiss: Describe “Pay”"));
    expect(screen.queryByText("Money.")).toBeNull();
    expect(screen.getByText("Rename “Teamwrk” to “Teamwork”")).toBeInTheDocument();
  });
});
