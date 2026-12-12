import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import App from "./App";
import QueriesView from "./QueriesView";
import { comparisonCsv, kappaLabel } from "./ComparisonPanel";
import { codingApi, ComparisonResult, getCoder } from "./api";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

const row = (document_id: number | null, document_name: string | null, kappa: number) => ({
  code_id: 1,
  code_name: "Stress",
  document_id,
  document_name,
  both: 25,
  a_only: 25,
  b_only: 25,
  neither: 25,
  agreement: 50,
  kappa,
});

const RESULT: ComparisonResult = {
  coder_a: "alice",
  coder_b: "bob",
  rows: [row(null, null, 0.49), row(4, "one.txt", 0), row(5, "two.txt", 1)],
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("coder name", () => {
  it("is sent with coding and defaults to the unnamed coder", async () => {
    const bodies: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init?: RequestInit) => {
        bodies.push(JSON.parse(init!.body as string));
        return json([]);
      }),
    );
    expect(getCoder()).toBe("human");
    await codingApi.code(1, 2, 0, 5);
    localStorage.setItem("aqas.coder", "alice");
    await codingApi.uncode(1, 2, 0, 5);
    expect(bodies).toEqual([
      { code_id: 2, start: 0, end: 5, coder: "human" },
      { code_id: 2, start: 0, end: 5, coder: "alice" },
    ]);
  });

  it("is set from the header", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url === "/api/health")
          return json({ status: "ok", version: "0.1.0", database: true, ai_available: false });
        if (url === "/api/projects") return json([{ id: 1, name: "Study", description: "" }]);
        return json([]);
      }),
    );
    render(<App />);
    fireEvent.click(await screen.findByText("Study"));
    fireEvent.change(await screen.findByLabelText("Coding as"), { target: { value: "bob" } });
    expect(getCoder()).toBe("bob");
  });
});

describe("ComparisonPanel", () => {
  it("compares two coders and shows kappa per code, with files on request", async () => {
    const calls: { url: string; body: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, body: init?.body ? JSON.parse(init.body as string) : undefined });
        if (url === "/api/projects/1/coders")
          return json([
            { name: "alice", reference_count: 3 },
            { name: "bob", reference_count: 2 },
          ]);
        if (url.endsWith("/queries/coding-comparison")) return json(RESULT);
        return json([]);
      }),
    );
    const code = {
      id: 1,
      project_id: 1,
      parent_id: null,
      name: "Stress",
      description: "",
      color: "#4f7cac",
      reference_count: 1,
      document_count: 1,
    };
    render(
      <QueriesView
        projectId={1}
        codes={[code]}
        onCodesChanged={vi.fn()}
        onOpenDocument={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "Coding comparison" }));
    fireEvent.click(await screen.findByLabelText("Compare code: Stress"));
    fireEvent.click(screen.getByText("Run query"));

    expect(await screen.findByText("0.49")).toBeInTheDocument();
    expect(screen.queryByText("one.txt")).toBeNull();
    expect(calls.find((c) => c.url.endsWith("/coding-comparison"))?.body).toMatchObject({
      coder_a: "alice",
      coder_b: "bob",
      code_ids: [1],
    });
    fireEvent.click(screen.getByLabelText("Show each file"));
    expect(screen.getByText("one.txt")).toBeInTheDocument();
    expect(screen.getByText("alice only")).toBeInTheDocument();
  });

  it("explains what to do with fewer than two coders", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json([{ name: "human", reference_count: 4 }])),
    );
    render(
      <QueriesView projectId={1} codes={[]} onCodesChanged={vi.fn()} onOpenDocument={vi.fn()} />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "Coding comparison" }));
    expect(await screen.findByText(/needs coding from two people/)).toBeInTheDocument();
  });

  it("labels kappa and exports CSV", () => {
    expect([0.2, 0.5, 0.9].map(kappaLabel)).toEqual(["poor", "fair to good", "excellent"]);
    expect(comparisonCsv(RESULT).split("\r\n")[1]).toBe("Stress,All files,0.49,50,25,25,25,25");
  });
});
