import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import SearchView from "./SearchView";
import SetsView from "./SetsView";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("SearchView", () => {
  it("shows file matches in context and opens results", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        json({
          query: "night",
          documents: [
            {
              id: 4,
              name: "int1.txt",
              hit_count: 1,
              hits: [{ start: 0, end: 5, before: "", match: "Night", after: "s were long" }],
            },
          ],
          items: [
            {
              type: "annotation",
              id: 9,
              name: "Annotation in int2.txt",
              snippet: "ask",
              document_id: 7,
            },
          ],
        }),
      ),
    );
    const onOpen = vi.fn();
    render(<SearchView projectId={1} query="night" onOpen={onOpen} />);
    expect(await screen.findByText("Night", { selector: "mark" })).toBeInTheDocument();
    fireEvent.click(screen.getByText("int1.txt"));
    fireEvent.click(screen.getByText("Annotation in int2.txt"));
    expect(onOpen.mock.calls).toEqual([
      [{ type: "document", id: 4 }],
      [{ type: "document", id: 7 }],
    ]);
  });
});

describe("SetsView", () => {
  it("adds an item to a set", async () => {
    const sets = [{ id: 1, name: "Nights", description: "", members: [] as unknown[] }];
    const added: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/projects/1/sets") return json(sets);
        if (url === "/api/projects/1/documents")
          return json([
            { id: 4, project_id: 1, name: "int1.txt", kind: "txt", size_bytes: 1, created_at: "" },
          ]);
        if (url === "/api/projects/1/cases") return json([]);
        if (url === "/api/projects/1/codes") return json([]);
        if (url === "/api/sets/1/members") {
          const body = JSON.parse(init!.body as string);
          added.push(body);
          sets[0].members = [{ type: "document", id: 4, name: "int1.txt" }];
          return json(sets[0]);
        }
        return json({}, 404);
      }),
    );
    render(<SetsView projectId={1} />);
    fireEvent.click(await screen.findByText("Nights"));
    fireEvent.change(screen.getByLabelText("Item to add"), { target: { value: "document:4" } });
    fireEvent.click(screen.getByText("Add to set"));
    await waitFor(() => expect(added).toEqual([[{ type: "document", id: 4 }]]));
    expect(await screen.findByLabelText("Remove int1.txt from set")).toBeInTheDocument();
  });
});
