import io
import wave

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.transcripts import (
    Segment,
    TranscriptError,
    build_text,
    parse_subtitles,
    parse_timestamped_text,
    parse_transcript,
)

SRT = """1
00:00:01,000 --> 00:00:04,500
Ana: Nights are exhausting.

2
00:00:05,000 --> 00:00:07,250
Ben: The team pulls together.
"""

VTT = """WEBVTT

00:01.000 --> 00:04.000
<v Ana>I sleep <i>badly</i>.

00:00:04.000 --> 00:00:06.000
No speaker here.
"""


def _wav(seconds=1):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 8000 * seconds)
    return buf.getvalue()


class FakeTranscriber:
    def __init__(self):
        self.calls = []
        self.error = None

    def transcribe(self, path):
        self.calls.append(path)
        if self.error:
            raise RuntimeError(self.error)
        return [Segment(0, 1500, " Hello there. "), Segment(1500, 3000, "Second bit.")]


@pytest.fixture
def fake():
    return FakeTranscriber()


@pytest.fixture
def client(tmp_path, fake):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}", storage_dir=tmp_path / "storage"
    )
    app = create_app(settings)
    app.state.transcriber_factory = lambda _s: fake
    with TestClient(app) as c:
        yield c


@pytest.fixture
def audio(client):
    pid = client.post("/api/projects", json={"name": "Media"}).json()["id"]
    files = [("files", ("interview.wav", _wav(), "audio/wav"))]
    res = client.post(f"/api/projects/{pid}/documents", files=files)
    assert res.status_code == 201, res.text
    doc = res.json()["imported"][0]
    return {"pid": pid, "id": doc["id"], "doc": doc}


def test_parsers():
    segs = parse_subtitles(SRT)
    assert [(s.start_ms, s.end_ms, s.speaker, s.text) for s in segs] == [
        (1000, 4500, "Ana", "Nights are exhausting."),
        (5000, 7250, "Ben", "The team pulls together."),
    ]
    segs = parse_subtitles(VTT)
    assert [(s.start_ms, s.end_ms, s.speaker, s.text) for s in segs] == [
        (1000, 4000, "Ana", "I sleep badly."),
        (4000, 6000, "", "No speaker here."),
    ]
    text = "[00:00:03] Facilitator: How are nights?\n[1:02:03.5] Ana: Hard.\ncontinued line\n"
    segs = parse_timestamped_text(text)
    assert [(s.start_ms, s.end_ms, s.speaker, s.text) for s in segs] == [
        (3000, 3723500, "Facilitator", "How are nights?"),
        (3723500, 3723500, "Ana", "Hard. continued line"),
    ]
    with pytest.raises(TranscriptError):
        parse_transcript("notes.docx", b"x")
    with pytest.raises(TranscriptError):
        parse_transcript("empty.srt", b"\n\n")


def test_build_text_offsets():
    text, placed = build_text(
        [Segment(0, 1, "  Hi  there ", "Ana"), Segment(1, 2, "   "), Segment(2, 3, "Yes")]
    )
    assert text == "Ana: Hi there\nYes"
    assert [(text[p.start : p.end], p.start_ms) for p in placed] == [
        ("Ana: Hi there", 0),
        ("Yes", 2),
    ]


def test_media_import_and_playback(client, audio):
    assert audio["doc"]["kind"] == "audio"
    res = client.get(f"/api/documents/{audio['id']}/media")
    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/wav"
    assert res.content == _wav()
    partial = client.get(f"/api/documents/{audio['id']}/media", headers={"Range": "bytes=0-9"})
    assert partial.status_code == 206 and len(partial.content) == 10
    body = client.get(f"/api/documents/{audio['id']}/transcript").json()
    assert body == {"status": "", "error": "", "content": "", "segments": []}
    assert client.get("/api/health").json()["transcription_available"] is True


def test_transcript_import_and_protection(client, audio):
    doc = audio["id"]
    res = client.post(
        f"/api/documents/{doc}/transcript", files={"file": ("t.srt", SRT.encode(), "text/plain")}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "done"
    assert body["content"] == "Ana: Nights are exhausting.\nBen: The team pulls together."
    seg = body["segments"][1]
    assert (seg["start_ms"], seg["speaker"]) == (5000, "Ben")
    assert body["content"][seg["start"] : seg["end"]] == "Ben: The team pulls together."
    assert client.get(f"/api/documents/{doc}").json()["content"] == body["content"]

    # Replacing is fine until something is anchored to the text.
    res = client.post(
        f"/api/documents/{doc}/transcript", files={"file": ("t.vtt", VTT.encode(), "text/vtt")}
    )
    assert res.json()["content"].startswith("Ana: I sleep badly.")
    code = client.post(f"/api/projects/{audio['pid']}/codes", json={"name": "Sleep"}).json()["id"]
    client.post(f"/api/documents/{doc}/code", json={"code_id": code, "start": 5, "end": 19})
    res = client.post(
        f"/api/documents/{doc}/transcript", files={"file": ("t.srt", SRT.encode(), "text/plain")}
    )
    assert res.status_code == 409
    assert client.post(f"/api/documents/{doc}/transcribe").status_code == 409

    bad = client.post(
        f"/api/documents/{doc}/transcript", files={"file": ("t.pdf", b"x", "application/pdf")}
    )
    assert bad.status_code in (409, 422)


def test_transcription_runs_in_background(client, fake, audio):
    doc = audio["id"]
    res = client.post(f"/api/documents/{doc}/transcribe")
    assert res.status_code == 202, res.text
    assert res.json()["status"] == "running"
    # TestClient runs background tasks before returning.
    body = client.get(f"/api/documents/{doc}/transcript").json()
    assert body["status"] == "done"
    assert body["content"] == "Hello there.\nSecond bit."
    assert [s["end_ms"] for s in body["segments"]] == [1500, 3000]
    assert len(fake.calls) == 1 and fake.calls[0].endswith(".wav")


def test_transcription_failure_and_missing_install(client, fake, audio):
    fake.error = "model download failed"
    client.post(f"/api/documents/{audio['id']}/transcribe")
    body = client.get(f"/api/documents/{audio['id']}/transcript").json()
    assert (body["status"], body["error"]) == ("failed", "model download failed")

    class ProxyError(Exception):
        __module__ = "httpx2"

    class Failing:
        def transcribe(self, path):
            raise ProxyError("403 Forbidden")

    client.app.state.transcriber_factory = lambda _s: Failing()
    client.post(f"/api/documents/{audio['id']}/transcribe")
    error = client.get(f"/api/documents/{audio['id']}/transcript").json()["error"]
    assert error.startswith("Could not download the Whisper model (403 Forbidden)")

    client.app.state.transcriber_factory = lambda _s: None
    res = client.post(f"/api/documents/{audio['id']}/transcribe")
    assert res.status_code == 503
    assert "--with-transcription" in res.json()["detail"]
    assert client.get("/api/health").json()["transcription_available"] is False


def test_text_files_are_not_media(client, audio):
    files = [("files", ("a.txt", b"hello", "text/plain"))]
    doc = client.post(f"/api/projects/{audio['pid']}/documents", files=files).json()["imported"][0]
    assert client.get(f"/api/documents/{doc['id']}/media").status_code == 422
    files = [("files", ("a.xyz", b"hello", "text/plain"))]
    res = client.post(f"/api/projects/{audio['pid']}/documents", files=files)
    assert res.status_code == 422
    assert "audio (MP3" in res.json()["detail"][0]["error"]
