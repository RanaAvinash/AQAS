import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import App from "./App";
import type { Code, Reference } from "./api";

type Doc = {
  id: number;
  project_id: number;
  name: string;
  kind: string;
  size_bytes: number;
  created_at: string;
  content: string;
};

function mockFetch() {
  const projects = [{ id: 1, name: "Pilot study", description: "" }];
  const docs: Doc[] = [
    {
      id: 10,
      project_id: 1,
      name: "interview-1.txt",
      kind: "txt",
      size_bytes: 2048,
      created_at: "",
      content: "I felt supported.",
    },
  ];
  const codes: Code[] = [];
  const refs: Reference[] = [];
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
  return vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (url === "/api/health")
      return json({ status: "ok", version: "0.1.0", database: true, ai_available: false });
    if (url === "/api/projects" && method === "POST")
      return json({ id: 2, ...JSON.parse(init!.body as string) }, 201);
    if (url === "/api/projects") return json(projects);
    if (url === "/api/projects/1/documents" && method === "POST") {
      const files = (init!.body as FormData).getAll("files") as File[];
      const imported = files
        .filter((f) => !f.name.endsWith(".png"))
        .map((f, i) => ({
          id: 20 + i,
          project_id: 1,
          name: f.name,
          kind: "pdf",
          size_bytes: f.size,
          created_at: "",
        }));
      const failed = files
        .filter((f) => f.name.endsWith(".png"))
        .map((f) => ({ name: f.name, error: "Unsupported file type." }));
      imported.forEach((d) => docs.push({ ...d, content: "" }));
      return json({ imported, failed }, 201);
    }
    if (url === "/api/projects/1/documents") return json(docs.map(({ content: _c, ...d }) => d));
    if (url === "/api/projects/1/codes" && method === "POST") {
      const body = JSON.parse(init!.body as string);
      const code = {
        id: 100 + codes.length,
        project_id: 1,
        parent_id: body.parent_id ?? null,
        name: body.name,
        description: "",
        color: "#4f7cac",
        reference_count: 0,
        document_count: 0,
      };
      codes.push(code);
      return json(code, 201);
    }
    if (url === "/api/projects/1/codes") return json(codes);
    if (url === "/api/documents/10/references") return json(refs);
    if (url === "/api/documents/10/code" && method === "POST") {
      const body = JSON.parse(init!.body as string);
      refs.push({ id: 500 + refs.length, document_id: 10, created_by: "human", ...body });
      const code = codes.find((c) => c.id === body.code_id)!;
      code.reference_count += 1;
      code.document_count = 1;
      return json(refs, 201);
    }
    if (url.match(/^\/api\/codes\/\d+\/references$/)) {
      const id = Number(url.split("/")[3]);
      return json(
        refs
          .filter((r) => r.code_id === id)
          .map((r) => ({
            ...r,
            document_name: "interview-1.txt",
            text: docs[0].content.slice(r.start, r.end),
            created_at: "",
          })),
      );
    }
    if (url === "/api/documents/10" && method === "DELETE")
      return new Response(null, { status: 204 });
    if (url === "/api/documents/10") return json(docs[0]);
    return json({ detail: "Not found" }, 404);
  });
}

describe("App", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", mockFetch());
    vi.stubGlobal("confirm", () => true);
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("shows API status and existing projects", async () => {
    render(<App />);
    expect(await screen.findByText("Pilot study")).toBeInTheDocument();
    expect(await screen.findByText(/API ok · v0.1.0 · AI off/)).toBeInTheDocument();
  });

  it("creates a project", async () => {
    render(<App />);
    await screen.findByText("Pilot study");
    fireEvent.change(screen.getByLabelText("New project"), {
      target: { value: "Teacher focus groups" },
    });
    fireEvent.click(screen.getByText("Create"));
    expect(await screen.findByText("Teacher focus groups")).toBeInTheDocument();
  });

  it("opens a project, views a file and deletes it", async () => {
    render(<App />);
    fireEvent.click(await screen.findByText("Pilot study"));
    fireEvent.click(await screen.findByText("interview-1.txt"));
    expect(await screen.findByText("I felt supported.")).toBeInTheDocument();
    expect(screen.getByText("2.0 KB")).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Delete interview-1.txt"));
    await waitFor(() => expect(screen.queryByText("interview-1.txt")).not.toBeInTheDocument());
    expect(screen.queryByText("I felt supported.")).not.toBeInTheDocument();
  });

  it("imports files and shows per-file errors", async () => {
    render(<App />);
    fireEvent.click(await screen.findByText("Pilot study"));
    await screen.findByText("interview-1.txt");
    const files = [new File(["%PDF"], "article.pdf"), new File(["x"], "photo.png")];
    fireEvent.change(screen.getByTestId("file-input"), { target: { files } });
    expect(await screen.findByText("article.pdf")).toBeInTheDocument();
    expect(screen.getByText("photo.png: Unsupported file type.")).toBeInTheDocument();
  });

  it("codes a text selection at a new code and lists it under Codes", async () => {
    render(<App />);
    fireEvent.click(await screen.findByText("Pilot study"));
    fireEvent.click(await screen.findByText("interview-1.txt"));
    const textNode = (await screen.findByText("I felt supported.")).firstChild!;

    // Select "supported" (offsets 7 to 16).
    const range = document.createRange();
    range.setStart(textNode, 7);
    range.setEnd(textNode, 16);
    window.getSelection()!.removeAllRanges();
    window.getSelection()!.addRange(range);
    fireEvent.mouseUp(textNode.parentElement!);
    expect(await screen.findByText("Selected 9 characters")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("New code name"), { target: { value: "Support" } });
    fireEvent.click(screen.getByText("Code at new"));
    const mark = (await screen.findAllByTitle("Support")).find((el) => el.tagName === "MARK")!;
    expect(mark.textContent).toBe("supported");
    expect(screen.getByText("Support (1)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Codes" }));
    fireEvent.click(await screen.findByRole("button", { name: "Support" }));
    expect(await screen.findByText("1 reference in 1 file")).toBeInTheDocument();
    expect(screen.getByText("supported", { selector: "blockquote" })).toBeInTheDocument();
  });
});
