"""Audio and video transcripts: parsing subtitle files, building the codable text, and
optional local transcription with faster-whisper.

A media file's ``Document.content`` is its transcript: one line per segment, with the
speaker's name first when known (``Ana: I sleep badly.``). Each segment also records
its times in the recording, so the viewer can play the passage being read or coded.
"""

import importlib.util
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePath
from typing import Protocol

AUDIO_TYPES = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".flac": "audio/flac",
}
VIDEO_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
}
MEDIA_TYPES = AUDIO_TYPES | VIDEO_TYPES


def media_kind(filename: str) -> str | None:
    ext = PurePath(filename).suffix.lower()
    if ext in AUDIO_TYPES:
        return "audio"
    if ext in VIDEO_TYPES:
        return "video"
    return None


def media_type(filename: str) -> str:
    return MEDIA_TYPES.get(PurePath(filename).suffix.lower(), "application/octet-stream")


class TranscriptError(ValueError):
    """A transcript file could not be read; the message is shown to the user."""


@dataclass
class Segment:
    start_ms: int
    end_ms: int
    text: str
    speaker: str = ""


@dataclass
class PlacedSegment(Segment):
    start: int = 0
    end: int = 0


def build_text(segments: Iterable[Segment]) -> tuple[str, list[PlacedSegment]]:
    """Join segments into transcript text and record where each one sits in it."""
    lines: list[str] = []
    placed: list[PlacedSegment] = []
    offset = 0
    for s in segments:
        text = " ".join(s.text.split())
        if not text:
            continue
        speaker = " ".join(s.speaker.split())[:100]
        line = f"{speaker}: {text}" if speaker else text
        if lines:
            offset += 1  # the "\n" between lines
        lines.append(line)
        placed.append(
            PlacedSegment(
                start_ms=max(0, s.start_ms),
                end_ms=max(s.start_ms, s.end_ms),
                text=text,
                speaker=speaker,
                start=offset,
                end=offset + len(line),
            )
        )
        offset += len(line)
    return "\n".join(lines), placed


# ---------- subtitle and text transcript parsing ----------

_CUE_TIME = re.compile(
    r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
)
_VOICE = re.compile(r"<v(?:\.[^ >]*)?\s+([^>]+)>")
_TAG = re.compile(r"<[^>]+>")
_STAMP = re.compile(r"^\s*\[?\(?((?:\d+:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)\]?\)?\s*[-–]?\s*(.*)$")
_SPEAKER = re.compile(r"^([A-Z][\w .'-]{0,40}):\s+(.+)$")


def _ms(h: str | None, m: str, s: str, frac: str) -> int:
    return ((int(h or 0) * 60 + int(m)) * 60 + int(s)) * 1000 + int(frac.ljust(3, "0")[:3])


def _stamp_ms(stamp: str) -> int:
    main, _, frac = stamp.replace(",", ".").partition(".")
    parts = [int(p) for p in main.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    h, m, s = parts
    return ((h * 60 + m) * 60 + s) * 1000 + int((frac or "0").ljust(3, "0")[:3])


def _split_speaker(text: str) -> tuple[str, str]:
    voice = _VOICE.search(text)
    if voice:
        return voice.group(1).strip(), _TAG.sub("", text).strip()
    text = _TAG.sub("", text).strip()
    match = _SPEAKER.match(text)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    return "", text


def parse_subtitles(text: str) -> list[Segment]:
    """Parse SRT or WebVTT cues into segments."""
    segments: list[Segment] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n").strip())
    for block in blocks:
        lines = [line for line in block.split("\n") if line.strip()]
        for i, line in enumerate(lines):
            match = _CUE_TIME.search(line)
            if match:
                g = match.groups()
                body = " ".join(lines[i + 1 :])
                speaker, words = _split_speaker(body)
                if words:
                    segments.append(Segment(_ms(*g[0:4]), _ms(*g[4:8]), words, speaker))
                break
    return segments


def parse_timestamped_text(text: str) -> list[Segment]:
    """Parse lines like ``[00:01:23] Ana: text``. Lines without a time continue the
    previous segment; each segment ends where the next one starts."""
    segments: list[Segment] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        match = _STAMP.match(line)
        if match and match.group(2):
            speaker, words = _split_speaker(match.group(2))
            segments.append(Segment(_stamp_ms(match.group(1)), 0, words, speaker))
        elif segments:
            segments[-1].text += " " + line
        else:
            speaker, words = _split_speaker(line)
            segments.append(Segment(0, 0, words, speaker))
    for current, following in zip(segments, segments[1:], strict=False):
        current.end_ms = max(current.start_ms, following.start_ms)
    if segments:
        segments[-1].end_ms = segments[-1].start_ms
    return segments


def parse_transcript(filename: str, data: bytes) -> list[Segment]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    ext = PurePath(filename).suffix.lower()
    if ext in (".srt", ".vtt") or "-->" in text:
        segments = parse_subtitles(text)
    elif ext == ".txt":
        segments = parse_timestamped_text(text)
    else:
        raise TranscriptError("Use an SRT, WebVTT (.vtt) or text (.txt) transcript.")
    if not segments:
        raise TranscriptError("No transcript text was found in the file.")
    return segments


# ---------- local transcription ----------


class Transcriber(Protocol):
    def transcribe(self, path: str) -> Iterable[Segment]: ...


def whisper_installed() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


class WhisperTranscriber:
    """Transcribes on this computer with faster-whisper; nothing is sent anywhere
    (apart from downloading the model once)."""

    def __init__(self, model: str, device: str):
        self.model_name = model
        self.device = device

    def transcribe(self, path: str) -> Iterable[Segment]:
        from faster_whisper import WhisperModel  # optional dependency

        model = WhisperModel(self.model_name, device=self.device, compute_type="default")
        segments, _info = model.transcribe(path, vad_filter=True)
        for s in segments:
            yield Segment(int(s.start * 1000), int(s.end * 1000), s.text)


def default_transcriber(settings) -> Transcriber | None:
    if not whisper_installed():
        return None
    return WhisperTranscriber(settings.whisper_model, settings.whisper_device)
