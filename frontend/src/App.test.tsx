import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import App from "./App";

function mockFetch() {
  const projects = [{ id: 1, name: "Pilot study", description: "" }];
  return vi.fn(async (url: string, init?: RequestInit) => {
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status });
    if (url === "/api/health")
      return json({ status: "ok", version: "0.1.0", database: true, ai_available: false });
    if (url === "/api/projects" && init?.method === "POST")
      return json({ id: 2, ...JSON.parse(init.body as string) }, 201);
    if (url === "/api/projects") return json(projects);
    return json({}, 404);
  });
}

describe("App", () => {
  beforeEach(() => vi.stubGlobal("fetch", mockFetch()));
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
});
