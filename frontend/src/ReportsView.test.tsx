import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import ReportsView from "./ReportsView";
import { Code } from "./api";

const code = (id: number, name: string): Code => ({
  id,
  project_id: 3,
  parent_id: null,
  name,
  description: "",
  color: "#4f7cac",
  reference_count: 0,
  document_count: 0,
});

afterEach(cleanup);

describe("ReportsView", () => {
  it("links to each report and limits the coding report to chosen codes", () => {
    render(<ReportsView projectId={3} codes={[code(1, "Hours"), code(2, "Pay")]} />);
    const hrefs = () => screen.getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(hrefs()).toEqual([
      "/api/projects/3/reports/codebook?format=docx",
      "/api/projects/3/reports/codebook?format=csv",
      "/api/projects/3/reports/coding?format=docx",
      "/api/projects/3/reports/coding?format=csv",
      "/api/projects/3/reports/cases",
    ]);
    fireEvent.click(screen.getByLabelText("Report code: Pay"));
    expect(hrefs()[2]).toBe("/api/projects/3/reports/coding?format=docx&code_id=2");
    expect(screen.getByText("1 code")).toBeInTheDocument();
  });
});
