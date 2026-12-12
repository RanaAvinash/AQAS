import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import CasesView from "./CasesView";

const classification = {
  id: 1,
  name: "Participant",
  case_count: 1,
  attributes: [
    { id: 11, name: "Age", type: "number" },
    { id: 12, name: "Role", type: "text" },
  ],
};

function setup() {
  const cases = [
    {
      id: 5,
      name: "P1",
      description: "",
      classification_id: 1,
      values: { "11": "34" },
      document_ids: [9],
      passage_count: 0,
    },
  ];
  const calls: { url: string; method: string; body: unknown }[] = [];
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : init?.body;
    calls.push({ url, method, body });
    if (url === "/api/projects/1/classifications") return json([classification]);
    if (url === "/api/projects/1/cases") return json(cases);
    if (url === "/api/projects/1/documents")
      return json([
        { id: 9, project_id: 1, name: "p1.txt", kind: "txt", size_bytes: 1, created_at: "" },
        { id: 10, project_id: 1, name: "p2.txt", kind: "txt", size_bytes: 1, created_at: "" },
      ]);
    if (url === "/api/cases/5/values") {
      Object.assign(cases[0].values, body);
      return json(cases[0]);
    }
    if (url === "/api/projects/1/cases/import")
      return json({
        classification,
        cases_created: 2,
        cases_updated: 1,
        attributes_created: [],
        errors: ["Row 4: no case name"],
      });
    if (url === "/api/projects/1/cases/from-documents") return json([], 201);
    return json({ detail: "Not found" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

describe("CasesView", () => {
  let calls: ReturnType<typeof setup>;
  beforeEach(() => {
    calls = setup();
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("shows attribute columns for a classification and saves an edited value", async () => {
    render(<CasesView projectId={1} onOpenMemo={() => {}} />);
    fireEvent.change(await screen.findByLabelText("Classification"), { target: { value: "1" } });
    const age = await screen.findByLabelText("Age for P1");
    expect(age).toHaveValue("34");

    const role = screen.getByLabelText("Role for P1");
    fireEvent.change(role, { target: { value: "Nurse" } });
    fireEvent.blur(role);
    await waitFor(() =>
      expect(calls.find((c) => c.url === "/api/cases/5/values")?.body).toEqual({ "12": "Nurse" }),
    );
  });

  it("creates cases from files that are not in a case", async () => {
    render(<CasesView projectId={1} onOpenMemo={() => {}} />);
    fireEvent.click(await screen.findByText("Create cases from files (1)"));
    await waitFor(() =>
      expect(calls.find((c) => c.url.endsWith("/from-documents"))?.body).toEqual({
        document_ids: [10],
        classification_id: null,
      }),
    );
  });

  it("imports a spreadsheet into the selected classification and reports the result", async () => {
    render(<CasesView projectId={1} onOpenMemo={() => {}} />);
    fireEvent.change(await screen.findByLabelText("Classification"), { target: { value: "1" } });
    const file = new File(["Participant,Age\nP2,40\n"], "people.csv");
    fireEvent.change(screen.getByTestId("sheet-input"), { target: { files: [file] } });
    expect(
      await screen.findByText("Imported 2 new and 1 existing cases. Skipped: Row 4: no case name"),
    ).toBeInTheDocument();
    const form = calls.find((c) => c.url.endsWith("/cases/import"))!.body as FormData;
    expect(form.get("classification_name")).toBe("Participant");
  });
});
