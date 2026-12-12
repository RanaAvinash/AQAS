import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import App from "./App";

type Doc = { id: number; project_id: number; name: string; kind: string; size_bytes: number; created_at: string; content: string };

function mockFetch() {
  const projects = [{ id: 1, name: "Pilot study", description: "" }];
  const docs: Doc[] = [
    { id: 10, project_id: 1, name: "interview-1.txt", kind: "txt", size_bytes: 2048, created_at: "", content: "I felt supported." },
  ];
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
        .map((f, i) => ({ id: 20 + i, project_id: 1, name: f.name, kind: "pdf", size_bytes: f.size, created_at: "" }));
      const failed = files
        .filter((f) => f.name.endsWith(".png"))
        .map((f) => ({ name: f.name, error: "Unsupported file type." }));
      return json({ imported, failed }, 201);
    }
    if (url === "/api/projects/1/documents") return json(docs.map(({ content: _c, ...d }) => d));
    if (url === "/api/documents/10" && method === "DELETE") return new Response(null, { status: 204 });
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
});
