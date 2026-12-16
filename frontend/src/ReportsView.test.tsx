import { afterEach, describe, expect, it, vi } from "vitest";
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

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stubAudit(events: unknown[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(events), { status: 200 })),
  );
}

describe("ReportsView", () => {
  it("links to each report and limits the coding report to chosen codes", () => {
    stubAudit([]);
    render(<ReportsView projectId={3} codes={[code(1, "Hours"), code(2, "Pay")]} />);
    const hrefs = () => screen.getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(hrefs()).toEqual([
      "/api/projects/3/reports/codebook?format=docx",
      "/api/projects/3/reports/codebook?format=csv",
      "/api/projects/3/reports/coding?format=docx",
      "/api/projects/3/reports/coding?format=csv",
      "/api/projects/3/reports/cases",
      "/api/projects/3/export/qdpx",
      "/api/projects/3/reports/ai-audit",
    ]);
    fireEvent.click(screen.getByLabelText("Report code: Pay"));
    expect(hrefs()[2]).toBe("/api/projects/3/reports/coding?format=docx&code_id=2");
    expect(screen.getByText("1 code")).toBeInTheDocument();
  });

  it("shows the latest AI activity", async () => {
    stubAudit([
      {
        id: 2,
        action: "accept",
        document_name: "fg1.txt",
        detail: "Sleep: “I sleep badly”",
        model: "claude-opus-5-5",
        created_at: "2026-12-16T10:00:00",
      },
    ]);
    render(<ReportsView projectId={3} codes={[]} />);
    expect(await screen.findByText("Sleep: “I sleep badly”")).toBeInTheDocument();
    expect(screen.getByText("fg1.txt")).toBeInTheDocument();
    expect(screen.queryByText("No AI activity in this project.")).toBeNull();
  });
});
