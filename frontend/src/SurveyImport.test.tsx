import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import SurveyImport from "./SurveyImport";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

const column = (index: number, name: string, role: string, samples: string[]) => ({
  index,
  name,
  role,
  type: "text",
  filled: samples.length,
  samples,
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("SurveyImport", () => {
  it("previews columns, lets you change roles and imports", async () => {
    let config: unknown = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/projects/4/surveys/preview")
          return json({
            rows: 3,
            columns: [
              column(0, "ID", "id", ["1", "2", "3"]),
              column(1, "Ward", "attribute", ["ICU", "ER"]),
              column(2, "What helps?", "attribute", ["Breaks"]),
            ],
          });
        if (url === "/api/projects/4/surveys/import") {
          config = JSON.parse((init?.body as FormData).get("config") as string);
          return json({
            classification: { id: 1, name: "Nurses" },
            cases_created: 3,
            cases_updated: 0,
            documents: [{ id: 8, name: "What helps?", answers: 3 }],
            errors: ["Row 4: no respondent id; row skipped"],
          });
        }
        return json({ detail: "unexpected" }, 500);
      }),
    );
    const onImported = vi.fn();
    render(<SurveyImport projectId={4} onImported={onImported} />);
    fireEvent.change(screen.getByLabelText("Survey file"), {
      target: { files: [new File(["x"], "r.csv")] },
    });
    expect(
      await screen.findByText("r.csv: 3 rows. Check what each column is."),
    ).toBeInTheDocument();
    // Numeric ids get a readable prefix.
    expect(screen.getByLabelText("Name prefix")).toHaveValue("Respondent ");

    fireEvent.change(screen.getByLabelText("Use of What helps?"), { target: { value: "open" } });
    fireEvent.change(screen.getByLabelText("Classification"), { target: { value: "Nurses" } });
    fireEvent.click(screen.getByText("Import responses"));

    expect(await screen.findByText(/Imported 3 respondents \(3 new\)/)).toBeInTheDocument();
    expect(screen.getByText("Row 4: no respondent id; row skipped")).toBeInTheDocument();
    expect(config).toEqual({
      roles: { "0": "id", "1": "attribute", "2": "open" },
      classification: "Nurses",
      case_prefix: "Respondent ",
    });
    expect(onImported).toHaveBeenCalled();
  });

  it("needs exactly one respondent column", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        json({
          rows: 1,
          columns: [column(0, "Name", "id", ["Ana"]), column(1, "Code", "attribute", ["A1"])],
        }),
      ),
    );
    render(<SurveyImport projectId={4} onImported={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Survey file"), {
      target: { files: [new File(["x"], "r.csv")] },
    });
    await screen.findByText(/1 row\./);
    expect(screen.getByLabelText("Name prefix")).toHaveValue("");
    // Choosing another ID column moves the role rather than allowing two.
    fireEvent.change(screen.getByLabelText("Use of Code"), { target: { value: "id" } });
    expect(screen.getByLabelText("Use of Name")).toHaveValue("attribute");
    fireEvent.change(screen.getByLabelText("Use of Code"), { target: { value: "ignore" } });
    expect(
      screen.getByText("Choose the column that identifies each respondent."),
    ).toBeInTheDocument();
    expect(screen.getByText("Import responses")).toBeDisabled();
  });
});
