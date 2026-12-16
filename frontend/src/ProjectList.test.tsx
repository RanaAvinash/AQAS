import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import ProjectList from "./ProjectList";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ProjectList QDPX import", () => {
  it("imports a file, reports what came in and opens the project", async () => {
    const sent: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/api/projects") return json([]);
        if (url === "/api/import/qdpx") {
          sent.push((init?.body as FormData).get("file"));
          return json(
            {
              project: { id: 9, name: "From MAXQDA", description: "" },
              counts: { files: 2, codes: 5 },
              warnings: ["Not imported: 1 audio files"],
            },
            201,
          );
        }
        return json({ detail: "unexpected" }, 500);
      }),
    );
    const onOpen = vi.fn();
    render(<ProjectList onOpen={onOpen} />);
    const file = new File(["zip"], "study.qdpx");
    fireEvent.change(screen.getByLabelText("Import a QDPX project"), {
      target: { files: [file] },
    });
    expect(await screen.findByText(/Imported “From MAXQDA”: 2 files, 5 codes/)).toBeInTheDocument();
    expect(screen.getByText("Not imported: 1 audio files")).toBeInTheDocument();
    expect((sent[0] as File).name).toBe("study.qdpx");
    fireEvent.click(screen.getByText("Open it"));
    expect(onOpen).toHaveBeenCalledWith({ id: 9, name: "From MAXQDA", description: "" });
  });

  it("shows why an import failed", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url === "/api/projects"
          ? json([])
          : json({ detail: "No project.qde file was found in the archive." }, 422),
      ),
    );
    render(<ProjectList onOpen={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Import a QDPX project"), {
      target: { files: [new File(["x"], "bad.qdpx")] },
    });
    expect(await screen.findByText(/No project.qde/)).toBeInTheDocument();
  });
});
