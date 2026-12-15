import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import ChartsView from "./ChartsView";
import { Code } from "./api";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

const code = (id: number, name: string, parent_id: number | null = null): Code => ({
  id,
  project_id: 1,
  parent_id,
  name,
  description: "",
  color: "#4f7cac",
  reference_count: 1,
  document_count: 1,
});

const CODES = [code(1, "Work"), code(2, "Hours", 1), code(3, "Pay")];

const summary = (id: number, name: string, parent_id: number | null, references: number) => ({
  id,
  parent_id,
  name,
  color: "#4f7cac",
  references,
  documents: 1,
  characters: references * 10,
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ChartsView", () => {
  it("ranks codes, switches order and measure, and shows coverage by file", async () => {
    const calls: { url: string; body: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, body: init?.body ? JSON.parse(init.body as string) : undefined });
        if (url.endsWith("/queries/code-summary"))
          return json([
            summary(2, "Hours", 1, 2),
            summary(3, "Pay", null, 5),
            summary(1, "Work", null, 0),
          ]);
        if (url.endsWith("/queries/code-coverage"))
          return json([
            {
              document_id: 7,
              document_name: "a.txt",
              references: 1,
              characters: 10,
              length: 100,
              coverage: 10,
            },
            {
              document_id: 8,
              document_name: "b.txt",
              references: 2,
              characters: 40,
              length: 100,
              coverage: 40,
            },
          ]);
        return json([]);
      }),
    );
    const onOpen = vi.fn();
    render(<ChartsView projectId={1} codes={CODES} onOpenDocument={onOpen} />);

    const chart = await screen.findByRole("list", { name: "Coding by code" });
    const labels = () =>
      within(chart)
        .getAllByRole("listitem")
        .map((li) => li.getAttribute("aria-label")?.split(".")[0]);
    expect(labels()).toEqual(["Pay: 5", "Hours: 2", "Work: 0"]);

    fireEvent.change(screen.getByDisplayValue("Most first"), { target: { value: "codebook" } });
    expect(labels()).toEqual(["Pay: 5", "Work: 0", "Hours: 2"]);

    fireEvent.change(screen.getByDisplayValue("Coded passages"), {
      target: { value: "characters" },
    });
    expect(labels()[0]).toBe("Pay: 50");

    fireEvent.focus(within(chart).getAllByRole("listitem")[0]);
    expect(screen.getByRole("tooltip").textContent).toContain("5 coded passages");

    fireEvent.click(screen.getByLabelText("Count subcodes in their parent"));
    expect(calls.filter((c) => c.url.endsWith("/code-summary")).at(-1)?.body).toMatchObject({
      include_subcodes: true,
    });

    fireEvent.change(screen.getByDisplayValue("Choose a code…"), { target: { value: "1" } });
    const cover = await screen.findByRole("list", { name: "Coverage by file" });
    const rows = within(cover).getAllByRole("listitem");
    expect(rows[0].getAttribute("aria-label")).toMatch(/^b\.txt: 40\.0%/);
    fireEvent.click(rows[0]);
    expect(onOpen).toHaveBeenCalledWith(8);

    fireEvent.click(screen.getAllByLabelText("Show as table")[0]);
    expect(screen.getByRole("table", { name: "Coding by code table" })).toBeInTheDocument();
  });
});
