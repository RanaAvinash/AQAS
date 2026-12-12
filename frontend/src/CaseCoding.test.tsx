import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import DocumentViewer from "./DocumentViewer";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("DocumentViewer case coding", () => {
  it("codes a selected passage at a case", async () => {
    const posted: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/projects/1/cases")
          return json([
            {
              id: 3,
              name: "Ana",
              description: "",
              classification_id: null,
              values: {},
              document_ids: [],
              passage_count: 0,
            },
          ]);
        if (url === "/api/documents/10/case-code") {
          const body = JSON.parse(init!.body as string);
          posted.push(body);
          return json([{ id: 1, document_id: 10, ...body }], 201);
        }
        if (url.startsWith("/api/documents/10/")) return json([]);
        return json({}, 404);
      }),
    );
    const doc = {
      id: 10,
      project_id: 1,
      name: "fg.txt",
      kind: "txt" as const,
      size_bytes: 10,
      created_at: "",
      content: "Ana: Nights are hard.",
    };
    render(<DocumentViewer doc={doc} codes={[]} onCodesChanged={() => {}} />);
    fireEvent.change(await screen.findByLabelText("Case to apply"), { target: { value: "3" } });
    const node = screen.getByText("Ana: Nights are hard.").firstChild!;
    const range = document.createRange();
    range.setStart(node, 0);
    range.setEnd(node, 21);
    window.getSelection()!.removeAllRanges();
    window.getSelection()!.addRange(range);
    fireEvent.mouseUp(node.parentElement!);
    fireEvent.click(screen.getByText("Code at case"));
    await waitFor(() => expect(posted).toEqual([{ case_id: 3, start: 0, end: 21 }]));
    expect(await screen.findByLabelText("Show coding stripes")).toBeChecked();
  });
});
