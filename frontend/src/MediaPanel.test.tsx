import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import MediaPanel, { formatTime, segmentAt } from "./MediaPanel";
import { DocumentFull, Transcript } from "./api";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

const CONTENT = "Ana: Nights are hard.\nBen: The team helps.";
const DOC: DocumentFull = {
  id: 5,
  project_id: 1,
  name: "interview.mp3",
  kind: "audio",
  size_bytes: 100,
  created_at: "2026-12-16T00:00:00Z",
  content: CONTENT,
};
const SEGMENTS = [
  { id: 1, start_ms: 1000, end_ms: 4000, start: 0, end: 21, speaker: "Ana" },
  { id: 2, start_ms: 5000, end_ms: 8000, start: 22, end: 42, speaker: "Ben" },
];
const DONE: Transcript = { status: "done", error: "", content: CONTENT, segments: SEGMENTS };

function stub(transcripts: Transcript[], canTranscribe = true) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push(`${init?.method ?? "GET"} ${url}`);
      if (url === "/api/health")
        return json({
          status: "ok",
          version: "0.1.0",
          database: true,
          ai_available: false,
          transcription_available: canTranscribe,
        });
      if (url === "/api/documents/5/transcript" && (init?.method ?? "GET") === "GET")
        return json(transcripts.length > 1 ? transcripts.shift() : transcripts[0]);
      if (url === "/api/documents/5/transcribe")
        return json({ ...transcripts[0], status: "running" }, 202);
      if (url === "/api/documents/5/transcript") return json(DONE);
      return json({ detail: "unexpected" }, 500);
    }),
  );
  return calls;
}

beforeEach(() => {
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("MediaPanel", () => {
  it("formats times and finds segments", () => {
    expect(formatTime(65_000)).toBe("1:05");
    expect(formatTime(3_725_000)).toBe("1:02:05");
    expect(segmentAt(SEGMENTS, 30)?.id).toBe(2);
    expect(segmentAt(SEGMENTS, 0)?.id).toBe(1);
  });

  it("plays the selected passage and jumps from the timeline", async () => {
    stub([DONE]);
    const { container } = render(
      <MediaPanel doc={DOC} selection={{ start: 23, end: 30 }} onTranscriptChanged={vi.fn()} />,
    );
    const audio = container.querySelector("audio") as HTMLAudioElement;
    expect(audio.getAttribute("src")).toBe("/api/documents/5/media");
    fireEvent.click(await screen.findByText("▸ Timeline (2)"));
    fireEvent.click(screen.getByText("▶ Play selection"));
    expect(audio.currentTime).toBe(5);
    expect(HTMLMediaElement.prototype.play).toHaveBeenCalled();

    // Playback stops at the end of the selected segment.
    audio.currentTime = 8.1;
    fireEvent.timeUpdate(audio);
    expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled();

    fireEvent.click(screen.getByLabelText("Play from 0:01"));
    expect(audio.currentTime).toBe(1);
    fireEvent.timeUpdate(audio);
    expect(screen.getByText("Ana: Nights are hard.").closest("li")).toHaveClass("playing");
  });

  it("transcribes locally and reloads the text when done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const empty: Transcript = { status: "", error: "", content: "", segments: [] };
    const running: Transcript = { ...empty, status: "running" };
    const calls = stub([empty, running, DONE]);
    const onChanged = vi.fn();
    render(
      <MediaPanel doc={{ ...DOC, content: "" }} selection={null} onTranscriptChanged={onChanged} />,
    );
    expect(await screen.findByText(/No transcript yet/)).toBeInTheDocument();
    fireEvent.click(await screen.findByText("Transcribe on this computer"));
    expect(await screen.findByText(/Transcribing on this computer/)).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(3000);
    });
    await act(async () => {
      vi.advanceTimersByTime(3000);
    });
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(calls).toContain("POST /api/documents/5/transcribe");
  });

  it("imports a transcript file and explains how to install Whisper", async () => {
    const empty: Transcript = { status: "", error: "", content: "", segments: [] };
    const calls = stub([empty], false);
    const onChanged = vi.fn();
    render(
      <MediaPanel doc={{ ...DOC, content: "" }} selection={null} onTranscriptChanged={onChanged} />,
    );
    expect(await screen.findByText(/--with-transcription/)).toBeInTheDocument();
    expect(screen.queryByText("Transcribe on this computer")).toBeNull();
    fireEvent.change(screen.getByLabelText("Transcript file"), {
      target: { files: [new File(["1\n00:00:01,000 --> 00:00:02,000\nHi"], "t.srt")] },
    });
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(calls).toContain("POST /api/documents/5/transcript");
  });
});
