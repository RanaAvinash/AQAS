import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import MemosView from "./MemosView";
import DocumentViewer from "./DocumentViewer";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("MemosView", () => {
  it("opens the requested memo and saves edits on blur", async () => {
    const memo = {
      id: 3,
      title: "Code memo",
      body: "First thoughts",
      link: { type: "code", id: 8 },
      link_name: "Fatigue",
      created_at: "2026-12-12T10:00:00Z",
      updated_at: "2026-12-12T10:00:00Z",
    };
    const patches: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/projects/1/memos") return json([memo]);
        if (url === "/api/memos/3" && init?.method === "PATCH") {
          const body = JSON.parse(init.body as string);
          patches.push(body);
          return json({ ...memo, ...body });
        }
        return json({}, 404);
      }),
    );
    render(<MemosView projectId={1} openMemoId={3} />);
    const text = await screen.findByLabelText("Memo text");
    expect(text).toHaveValue("First thoughts");
    expect(screen.getByText('Linked to code "Fatigue"')).toBeInTheDocument();

    fireEvent.change(text, { target: { value: "Fatigue peaks on nights." } });
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
    fireEvent.blur(text);
    await waitFor(() =>
      expect(patches).toEqual([{ title: "Code memo", body: "Fatigue peaks on nights." }]),
    );
    expect(await screen.findByText("Saved")).toBeInTheDocument();
  });
});

describe("DocumentViewer annotations", () => {
  it("annotates a selection and lists the annotation", async () => {
    const created: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/documents/10/references") return json([]);
        if (url === "/api/documents/10/annotations" && init?.method === "POST") {
          const body = JSON.parse(init.body as string);
          created.push(body);
          return json(
            {
              id: 1,
              document_id: 10,
              document_name: "a.txt",
              text: "rota",
              created_at: "",
              ...body,
            },
            201,
          );
        }
        if (url === "/api/documents/10/annotations") return json([]);
        return json({}, 404);
      }),
    );
    const doc = {
      id: 10,
      project_id: 1,
      name: "a.txt",
      kind: "txt" as const,
      size_bytes: 10,
      created_at: "",
      content: "The rota helped.",
    };
    render(<DocumentViewer doc={doc} codes={[]} onCodesChanged={() => {}} />);
    const node = (await screen.findByText("The rota helped.")).firstChild!;
    const range = document.createRange();
    range.setStart(node, 4);
    range.setEnd(node, 8);
    window.getSelection()!.removeAllRanges();
    window.getSelection()!.addRange(range);
    fireEvent.mouseUp(node.parentElement!);

    fireEvent.click(await screen.findByText("Annotate"));
    fireEvent.change(screen.getByLabelText("Annotation text"), {
      target: { value: "Which rota?" },
    });
    fireEvent.click(screen.getByText("Save annotation"));
    expect(await screen.findByText("Annotations (1)")).toBeInTheDocument();
    expect(created).toEqual([{ start: 4, end: 8, body: "Which rota?" }]);
    expect(screen.getByText("rota", { selector: ".annotated" })).toBeInTheDocument();
  });
});
