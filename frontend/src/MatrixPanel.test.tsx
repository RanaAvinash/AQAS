import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import QueriesView from "./QueriesView";
import { matrixCsv } from "./MatrixPanel";
import { Code, MatrixResult } from "./api";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

const code = (id: number, name: string): Code => ({
  id,
  project_id: 1,
  parent_id: null,
  name,
  description: "",
  color: "#4f7cac",
  reference_count: 1,
  document_count: 1,
});

const RESULT: MatrixResult = {
  rows: [
    { id: 1, label: "Hours" },
    { id: 2, label: "Pay" },
  ],
  columns: [
    { id: 10, label: "Ana", value: null },
    { id: 11, label: "Ben, Jr", value: null },
  ],
  cells: [
    [
      { references: 2, documents: 1, characters: 40 },
      { references: 0, documents: 0, characters: 0 },
    ],
    [
      { references: 1, documents: 1, characters: 14 },
      { references: 3, documents: 2, characters: 90 },
    ],
  ],
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("MatrixPanel", () => {
  it("runs a codes by cases matrix and opens a cell", async () => {
    const calls: { url: string; body: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const body = init?.body ? JSON.parse(init.body as string) : undefined;
        calls.push({ url, body });
        if (url === "/api/projects/1/sets" || url === "/api/projects/1/classifications")
          return json([]);
        if (url === "/api/projects/1/cases")
          return json([
            { id: 10, name: "Ana", values: {} },
            { id: 11, name: "Ben, Jr", values: {} },
          ]);
        if (url.endsWith("/queries/matrix")) return json(RESULT);
        if (url.endsWith("/queries/coding"))
          return json({
            passage_count: 1,
            document_count: 1,
            character_count: 14,
            passages: [
              {
                document_id: 7,
                document_name: "fg1.txt",
                start: 0,
                end: 14,
                text: "the pay is low",
                truncated: false,
              },
            ],
          });
        return json({ detail: "unexpected" }, 500);
      }),
    );
    render(
      <QueriesView
        projectId={1}
        codes={[code(1, "Hours"), code(2, "Pay")]}
        onCodesChanged={vi.fn()}
        onOpenDocument={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "Matrix" }));
    fireEvent.click(screen.getByLabelText("Row: Pay"));
    fireEvent.click(screen.getByLabelText("Row: Hours"));
    fireEvent.click(await screen.findByLabelText("Column: Ana"));
    fireEvent.click(screen.getByLabelText("Column: Ben, Jr"));
    fireEvent.click(screen.getByText("Run query"));

    const cell = await screen.findByLabelText("Pay × Ana: 1");
    expect(calls.find((c) => c.url.endsWith("/queries/matrix"))?.body).toMatchObject({
      rows: [1, 2],
      column_kind: "cases",
      column_ids: [10, 11],
    });
    fireEvent.change(screen.getByLabelText("Cell value"), { target: { value: "characters" } });
    expect(screen.getByLabelText("Pay × Ben, Jr: 90")).toBeInTheDocument();

    fireEvent.click(cell);
    expect(await screen.findByText("the pay is low")).toBeInTheDocument();
    expect(calls.find((c) => c.url.endsWith("/queries/coding"))?.body).toMatchObject({
      all_of: [2],
      case_ids: [10],
    });
  });

  it("exports CSV with quoting", () => {
    expect(matrixCsv(RESULT, "references")).toBe(',Ana,"Ben, Jr"\r\nHours,2,0\r\nPay,1,3\r\n');
  });
});
