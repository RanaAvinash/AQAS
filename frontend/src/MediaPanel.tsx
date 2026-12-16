import { useEffect, useRef, useState } from "react";
import { api, DocumentFull, mediaApi, Transcript, TranscriptSegment } from "./api";

const POLL_MS = 3000;

export function formatTime(ms: number): string {
  const total = Math.floor(ms / 1000);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}

/** The segment that holds a text offset (or the last one that starts before it). */
export function segmentAt(segments: TranscriptSegment[], offset: number): TranscriptSegment | null {
  let found: TranscriptSegment | null = null;
  for (const s of segments) {
    if (s.start <= offset) found = s;
    else break;
  }
  return found;
}

/**
 * Player and transcript tools for an audio or video file: play, jump from the
 * transcript to the recording, import a transcript or transcribe locally.
 */
export default function MediaPanel({
  doc,
  selection,
  onTranscriptChanged,
}: {
  doc: DocumentFull;
  selection: { start: number; end: number } | null;
  onTranscriptChanged: () => void;
}) {
  const player = useRef<HTMLMediaElement | null>(null);
  const stopAt = useRef<number | null>(null);
  const [transcript, setTranscript] = useState<Transcript | null>(null);
  const [canTranscribe, setCanTranscribe] = useState(false);
  const [current, setCurrent] = useState<number | null>(null);
  const [showTimeline, setShowTimeline] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    api
      .health()
      .then((h) => live && setCanTranscribe(Boolean(h.transcription_available)))
      .catch(() => live && setCanTranscribe(false));
    mediaApi
      .transcript(doc.id)
      .then((t) => live && setTranscript(t))
      .catch((e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [doc.id]);

  // While transcription runs, check on it and reload the text when it finishes.
  useEffect(() => {
    if (transcript?.status !== "running") return;
    const timer = window.setInterval(async () => {
      try {
        const next = await mediaApi.transcript(doc.id);
        setTranscript(next);
        if (next.status !== "running") onTranscriptChanged();
      } catch (e) {
        setError((e as Error).message);
      }
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [transcript?.status, doc.id, onTranscriptChanged]);

  const segments = transcript?.segments ?? [];

  function play(fromMs: number, toMs: number | null = null) {
    const el = player.current;
    if (!el) return;
    el.currentTime = fromMs / 1000;
    stopAt.current = toMs;
    void el.play().catch(() => undefined);
  }

  function playSelection() {
    if (!selection) return;
    const first = segmentAt(segments, selection.start);
    const last = segmentAt(segments, Math.max(selection.start, selection.end - 1));
    if (first) play(first.start_ms, last && last.end_ms > first.start_ms ? last.end_ms : null);
  }

  function onTimeUpdate() {
    const el = player.current;
    if (!el) return;
    const ms = el.currentTime * 1000;
    if (stopAt.current !== null && ms >= stopAt.current) {
      el.pause();
      stopAt.current = null;
    }
    const playing = segments.filter((s) => s.start_ms <= ms).at(-1);
    setCurrent(playing ? playing.id : null);
  }

  async function run(action: () => Promise<Transcript>) {
    setBusy(true);
    setError(null);
    try {
      const next = await action();
      setTranscript(next);
      if (next.status !== "running") onTranscriptChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const running = transcript?.status === "running";
  const Player = doc.kind === "video" ? "video" : "audio";

  return (
    <section className="media-panel" aria-label="Recording">
      <Player
        ref={(el: HTMLMediaElement | null) => {
          player.current = el;
        }}
        className={`media-player ${doc.kind}`}
        src={mediaApi.url(doc.id)}
        controls
        preload="metadata"
        onTimeUpdate={onTimeUpdate}
      />
      <div className="media-actions">
        <button
          type="button"
          disabled={!selection || segments.length === 0}
          onClick={playSelection}
          title="Play the part of the recording you selected in the transcript"
        >
          ▶ Play selection
        </button>
        <label className={`button-like${busy || running ? " disabled" : ""}`}>
          Import transcript
          <input
            type="file"
            accept=".srt,.vtt,.txt"
            hidden
            aria-label="Transcript file"
            disabled={busy || running}
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) run(() => mediaApi.importTranscript(doc.id, file));
            }}
          />
        </label>
        {canTranscribe && (
          <button
            type="button"
            disabled={busy || running}
            onClick={() => run(() => mediaApi.transcribe(doc.id))}
          >
            Transcribe on this computer
          </button>
        )}
      </div>
      {running && (
        <p className="hint" role="status">
          Transcribing on this computer… this can take a while for long recordings. You can keep
          working.
        </p>
      )}
      {transcript?.status === "failed" && (
        <p className="error">Transcription failed: {transcript.error}</p>
      )}
      {error && <p className="error">{error}</p>}
      {!running && doc.content === "" && (
        <p className="hint">
          No transcript yet. Import an SRT, WebVTT or timestamped text file
          {canTranscribe
            ? ", or transcribe it here. The recording stays on this computer."
            : ". To transcribe here, run the AQAS installer again with --with-transcription."}
        </p>
      )}
      {segments.length > 0 && (
        <div className="media-timeline">
          <button
            type="button"
            className="link"
            aria-expanded={showTimeline}
            onClick={() => setShowTimeline(!showTimeline)}
          >
            {showTimeline ? "▾" : "▸"} Timeline ({segments.length})
          </button>
          {showTimeline && (
            <ol>
              {segments.map((s) => (
                <li key={s.id} className={s.id === current ? "playing" : undefined}>
                  <button
                    type="button"
                    className="link"
                    aria-label={`Play from ${formatTime(s.start_ms)}`}
                    onClick={() => play(s.start_ms)}
                  >
                    {formatTime(s.start_ms)}
                  </button>
                  <span>{doc.content.slice(s.start, s.end)}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  );
}
