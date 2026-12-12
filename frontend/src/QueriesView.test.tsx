import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import QueriesView from "./QueriesView";
import { Code } from "./api";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

const code = (id: number, name: string, parent_id: number | null = null): Code => ({
  id,
  project_id: 1,
  parent_id,
  name,
  description: "",
  color: "#4f7cac",
  reference_count: 1,
  document_count: 1,
});

const CODES = [code(1, "Hours"), code(2, "Negative")];

function stubFetch(handler: (url: string, body: unknown) => Response | undefined) {
  const calls: { url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(init.body as string) : undefined;
      calls.push({ url, body });
      if (url === "/api/projects/1/sets" || url === "/api/projects/1/cases") return json([]);
      if (url === "/api/projects/1/classifications")
        return json([
          {
            id: 3,
            name: "Person",
            case_count: 2,
            attributes: [{ id: 5, name: "Shift", type: "text" }],
          },
        ]);
      return handler(url, body) ?? json({ detail: "unexpected" }, 500);
    }),
  );
  return calls;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("QueriesView", () => {
  it("runs a word frequency query and shows a cloud and table", async () => {
    const calls = stubFetch((url) =>
      url.endsWith("/queries/word-frequency")
        ? json({
            total_words: 10,
            document_count: 2,
            words: [
              { word: "shifts", count: 3, percentage: 30, document_count: 1 },
              { word: "pay", count: 2, percentage: 20, document_count: 2 },
            ],
          })
        : undefined,
    );
    render(
      <QueriesView projectId={1} codes={CODES} onCodesChanged={vi.fn()} onOpenDocument={vi.fn()} />,
    );
    fireEvent.change(screen.getByPlaceholderText("e.g. interviewer, okay"), {
      target: { value: "ana, ben" },
    });
    fireEvent.change(await screen.findByLabelText("Attribute"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Attribute value"), { target: { value: "Night" } });
    fireEvent.click(screen.getByText("Run query"));

    expect(await screen.findByText("30.00%")).toBeInTheDocument();
    expect(screen.getByLabelText("Word cloud").textContent).toBe("payshifts");
    const sent = calls.find((c) => c.url.endsWith("/queries/word-frequency"))?.body;
    expect(sent).toMatchObject({
      extra_stop_words: ["ana", "ben"],
      attribute_id: 5,
      attribute_value: "Night",
      exclude_stop_words: true,
    });
  });

  it("runs a coding query, opens a file and saves results as a code", async () => {
    const passages = [
      {
        document_id: 7,
        document_name: "fg1.txt",
        start: 5,
        end: 26,
        text: "Night shifts are hard",
        truncated: false,
      },
    ];
    const calls = stubFetch((url) => {
      if (url.endsWith("/queries/coding"))
        return json({ passage_count: 1, document_count: 1, character_count: 21, passages });
      if (url === "/api/projects/1/codes") return json(code(9, "Hard nights"), 201);
      if (url === "/api/documents/7/code") return json([]);
      return undefined;
    });
    const onOpen = vi.fn();
    const onChanged = vi.fn();
    render(
      <QueriesView
        projectId={1}
        codes={CODES}
        onCodesChanged={onChanged}
        onOpenDocument={onOpen}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "Coding query" }));
    fireEvent.change(screen.getByLabelText("Use of Hours"), { target: { value: "all" } });
    fireEvent.change(screen.getByLabelText("Use of Negative"), { target: { value: "none" } });
    fireEvent.click(screen.getByText("Run query"));

    expect(await screen.findByText("Night shifts are hard")).toBeInTheDocument();
    expect(calls.find((c) => c.url.endsWith("/queries/coding"))?.body).toMatchObject({
      all_of: [1],
      any_of: [],
      none_of: [2],
      include_subcodes: true,
    });
    fireEvent.click(screen.getByText("fg1.txt"));
    expect(onOpen).toHaveBeenCalledWith(7);

    fireEvent.change(screen.getByLabelText("New code name"), { target: { value: "Hard nights" } });
    fireEvent.click(screen.getByText("Save results as a code"));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(calls.find((c) => c.url === "/api/documents/7/code")?.body).toEqual({
      code_id: 9,
      start: 5,
      end: 26,
      coder: "human",
    });
    expect(screen.getByText(/Saved 1 passage to/)).toBeInTheDocument();
  });
});
