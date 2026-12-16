import json

import pytest
from fastapi.testclient import TestClient

from app.ai import AIError, RawProposal, RawSentiment, RawSuggestion, SummaryResult, _schema
from app.api.ai import locate
from app.config import Settings
from app.main import create_app

TEXT = (
    "Ana: Night shifts are hard and I sleep badly.\n"
    "Ben: The team pulls together on the ward.\n"
    "Ana: The pay   does not reflect the strain."
)


class FakeAI:
    model = "fake-model"

    def __init__(self):
        self.calls = []
        self.suggestions = []
        self.sentiment = []
        self.proposals = []
        self.reviewed = []
        self.error = None

    def summarize(self, name, text):
        self.calls.append(("summarize", name))
        if self.error:
            raise AIError(self.error)
        return SummaryResult(
            summary=" Nurses discuss shifts. ", key_points=["Sleep", "", "Pay\nis low"]
        )

    def suggest_codes(self, name, text, codebook, allow_new_codes):
        self.calls.append(("suggest", [c.name for c in codebook], allow_new_codes))
        return self.suggestions

    def classify_sentiment(self, name, text):
        self.calls.append(("sentiment", name))
        return self.sentiment

    def review_codebook(self, codes):
        self.reviewed = codes
        return self.proposals


@pytest.fixture
def fake():
    return FakeAI()


@pytest.fixture
def client(tmp_path, fake):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        storage_dir=tmp_path / "storage",
        ai_enabled=True,
        anthropic_api_key="test-key",
    )
    app = create_app(settings)
    app.state.ai_factory = lambda _settings: fake
    with TestClient(app) as c:
        yield c


@pytest.fixture
def project(client):
    pid = client.post("/api/projects", json={"name": "AI"}).json()["id"]
    files = [("files", ("fg1.txt", TEXT.encode(), "text/plain"))]
    doc = client.post(f"/api/projects/{pid}/documents", files=files).json()["imported"][0]["id"]
    sleep = client.post(f"/api/projects/{pid}/codes", json={"name": "Sleep"}).json()["id"]
    return {"id": pid, "doc": doc, "sleep": sleep}


def test_locate():
    assert locate(TEXT, "Night shifts are hard") == (5, 26)
    start, end = locate(TEXT, "the pay does not reflect")
    assert TEXT[start:end] == "The pay   does not reflect"
    assert locate(TEXT, "not in the text") is None
    assert locate(TEXT, "   ") is None


def test_schema_is_strict():
    schema = _schema(SummaryResult)
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["summary", "key_points"]
    nested = _schema(type("X", (SummaryResult,), {}))
    assert "title" not in nested


def test_ai_off_by_default(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'off.db'}", storage_dir=tmp_path)
    with TestClient(create_app(settings)) as c:
        pid = c.post("/api/projects", json={"name": "P"}).json()["id"]
        files = [("files", ("a.txt", b"hello", "text/plain"))]
        doc = c.post(f"/api/projects/{pid}/documents", files=files).json()["imported"][0]["id"]
        res = c.post(f"/api/documents/{doc}/ai/summary")
        assert res.status_code == 503
        assert "AQAS_AI_ENABLED" in res.json()["detail"]
        assert c.get(f"/api/documents/{doc}/ai/summary").json() is None


def test_summary_is_stored_and_replaced(client, fake, project):
    doc = project["doc"]
    res = client.post(f"/api/documents/{doc}/ai/summary")
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["summary"], body["key_points"], body["model"]) == (
        "Nurses discuss shifts.",
        ["Sleep", "Pay is low"],
        "fake-model",
    )
    assert client.get(f"/api/documents/{doc}/ai/summary").json()["summary"] == body["summary"]
    client.post(f"/api/documents/{doc}/ai/summary")
    assert fake.calls == [("summarize", "fg1.txt"), ("summarize", "fg1.txt")]

    fake.error = "Claude declined to analyse this text."
    res = client.post(f"/api/documents/{doc}/ai/summary")
    assert (res.status_code, res.json()["detail"]) == (502, fake.error)


def _s(quote, code, new=False, why="fits"):
    return RawSuggestion(quote=quote, code_name=code, is_new_code=new, rationale=why)


def test_suggestions_are_matched_filtered_and_replaced(client, fake, project):
    doc = project["doc"]
    fake.suggestions = [
        _s("I sleep badly", "sleep"),  # case-insensitive code match
        _s("I sleep badly", "Sleep"),  # duplicate
        _s("made up quote", "Sleep"),  # not in text
        _s("The team pulls together", "Teamwork", new=True),
        _s("the pay does not reflect the strain", "Pay", new=True),  # spacing differs
    ]
    res = client.post(f"/api/documents/{doc}/ai/suggestions", json={})
    assert res.status_code == 200, res.text
    out = res.json()
    assert [(s["code_name"], s["is_new_code"], s["text"]) for s in out] == [
        ("Sleep", False, "I sleep badly"),
        ("Teamwork", True, "The team pulls together"),
        ("Pay", True, "The pay   does not reflect the strain"),
    ]
    assert fake.calls[-1] == ("suggest", ["Sleep"], True)

    fake.suggestions = [_s("Night shifts are hard", "Sleep"), _s("x", "Nope", new=True)]
    out = client.post(
        f"/api/documents/{doc}/ai/suggestions", json={"allow_new_codes": False}
    ).json()
    assert [s["text"] for s in out] == ["Night shifts are hard"]
    assert client.get(f"/api/documents/{doc}/ai/suggestions").json() == out


def test_accept_and_reject(client, fake, project):
    pid, doc = project["id"], project["doc"]
    fake.suggestions = [
        _s("I sleep badly", "Sleep"),
        _s("The team pulls together", "Teamwork", new=True),
        _s("on the ward", "Teamwork", new=True),
        _s("Night shifts are hard", "Sleep"),
    ]
    out = client.post(f"/api/documents/{doc}/ai/suggestions", json={}).json()
    ids = {s["text"]: s["id"] for s in out}

    res = client.post(f"/api/suggestions/{ids['I sleep badly']}/accept")
    assert res.status_code == 200, res.text
    refs = res.json()["references"]
    assert [(r["created_by"], TEXT[r["start"] : r["end"]]) for r in refs] == [
        ("ai", "I sleep badly")
    ]

    res = client.post(f"/api/suggestions/{ids['The team pulls together']}/accept").json()
    teamwork = res["suggestion"]["code_id"]
    codes = {c["name"]: c for c in client.get(f"/api/projects/{pid}/codes").json()}
    assert codes["Teamwork"]["id"] == teamwork
    assert codes["Teamwork"]["description"] == "Suggested by AI"
    pending = client.get(f"/api/documents/{doc}/ai/suggestions").json()
    ward = next(s for s in pending if s["text"] == "on the ward")
    assert (ward["code_id"], ward["is_new_code"]) == (teamwork, False)

    res = client.post(f"/api/suggestions/{ids['Night shifts are hard']}/reject")
    assert res.json()["status"] == "rejected"
    assert client.post(f"/api/suggestions/{ids['Night shifts are hard']}/accept").status_code == 409
    assert len(client.get(f"/api/documents/{doc}/ai/suggestions").json()) == 1

    coders = client.get(f"/api/projects/{pid}/coders").json()
    assert coders == [{"name": "ai", "reference_count": 2}]


def test_deleting_code_or_file_removes_suggestions(client, fake, project):
    doc, sleep = project["doc"], project["sleep"]
    fake.suggestions = [_s("I sleep badly", "Sleep")]
    client.post(f"/api/documents/{doc}/ai/suggestions", json={})
    client.delete(f"/api/codes/{sleep}")
    assert client.get(f"/api/documents/{doc}/ai/suggestions").json() == []


def _feel(quote, sentiment, why="tone"):
    return RawSentiment(quote=quote, sentiment=sentiment, rationale=why)


def test_sentiment_suggestions_create_codes_under_sentiment(client, fake, project):
    pid, doc = project["id"], project["doc"]
    fake.suggestions = [_s("I sleep badly", "Sleep")]
    client.post(f"/api/documents/{doc}/ai/suggestions", json={})
    fake.sentiment = [
        _feel("Night shifts are hard", "Moderately negative"),
        _feel("I sleep badly", "Moderately negative"),
        _feel("The team pulls together", "Very positive"),
        _feel("not in the file", "Very positive"),
        _feel("The team pulls together", "Very positive"),
    ]
    res = client.post(f"/api/documents/{doc}/ai/sentiment")
    assert res.status_code == 200, res.text
    out = res.json()
    assert [(s["kind"], s["code_name"], s["is_new_code"], s["text"]) for s in out] == [
        ("sentiment", "Moderately negative", True, "Night shifts are hard"),
        ("sentiment", "Moderately negative", True, "I sleep badly"),
        ("sentiment", "Very positive", True, "The team pulls together"),
    ]
    # Thematic suggestions are kept alongside sentiment ones.
    kinds = [s["kind"] for s in client.get(f"/api/documents/{doc}/ai/suggestions").json()]
    assert sorted(kinds) == ["codes", "sentiment", "sentiment", "sentiment"]

    res = client.post(f"/api/suggestions/{out[0]['id']}/accept")
    assert res.status_code == 200, res.text
    codes = {c["name"]: c for c in client.get(f"/api/projects/{pid}/codes").json()}
    root, neg = codes["Sentiment"], codes["Moderately negative"]
    assert root["parent_id"] is None and neg["parent_id"] == root["id"]
    pending = client.get(f"/api/documents/{doc}/ai/suggestions").json()
    sleep = next(s for s in pending if s["kind"] == "sentiment" and s["text"] == "I sleep badly")
    assert (sleep["code_id"], sleep["is_new_code"]) == (neg["id"], False)

    res = client.post(f"/api/documents/{doc}/ai/suggestions/accept-all", json={"kind": "sentiment"})
    assert res.status_code == 200, res.text
    assert res.json()["accepted"] == 2
    left = client.get(f"/api/documents/{doc}/ai/suggestions").json()
    assert [s["kind"] for s in left] == ["codes"]
    codes = {c["name"]: c for c in client.get(f"/api/projects/{pid}/codes").json()}
    assert codes["Very positive"]["parent_id"] == root["id"]
    assert codes["Moderately negative"]["reference_count"] == 2

    # Running again offers only passages not yet coded at that sentiment.
    out = client.post(f"/api/documents/{doc}/ai/sentiment").json()
    assert out == []
    assert len([c for c in codes.values() if c["name"] == "Sentiment"]) == 1


def test_accept_all_suggestions(client, fake, project):
    pid, doc = project["id"], project["doc"]
    fake.suggestions = [
        _s("I sleep badly", "Sleep"),
        _s("The team pulls together", "Teamwork", new=True),
        _s("on the ward", "Teamwork", new=True),
    ]
    client.post(f"/api/documents/{doc}/ai/suggestions", json={})
    res = client.post(f"/api/documents/{doc}/ai/suggestions/accept-all", json={})
    assert res.json()["accepted"] == 3
    assert len(res.json()["references"]) == 3
    names = [c["name"] for c in client.get(f"/api/projects/{pid}/codes").json()]
    assert names.count("Teamwork") == 1


def _p(action, code_id, target=0, new_name="", description="", why="clearer"):
    return RawProposal(
        action=action,
        code_id=code_id,
        target_code_id=target,
        new_name=new_name,
        description=description,
        rationale=why,
    )


def test_codebook_review_and_apply(client, fake, project):
    pid, doc, sleep = project["id"], project["doc"], project["sleep"]

    def code(name, parent=None):
        body = {"name": name, "parent_id": parent}
        return client.post(f"/api/projects/{pid}/codes", json=body).json()["id"]

    typo, dup = code("Teamwrk"), code("Team work")
    child = code("Handover", dup)
    root = code("Sentiment")
    neg = code("Very negative", root)
    client.post(f"/api/documents/{doc}/code", json={"code_id": typo, "start": 46, "end": 69})
    client.post(f"/api/documents/{doc}/code", json={"code_id": dup, "start": 0, "end": 3})

    fake.proposals = [
        _p("describe", sleep, description="Talk about sleep and rest."),
        _p("rename", typo, new_name="Teamwork"),
        _p("merge", dup, target=typo),
        _p("merge", dup, target=typo),  # duplicate
        _p("describe", 999, description="x"),  # unknown code
        _p("describe", sleep, description="  "),  # empty
        _p("rename", typo, new_name="Teamwrk"),  # unchanged
        _p("merge", dup, target=child),  # into its own child
        _p("merge", typo, target=neg),  # sentiment codes are left alone
    ]
    res = client.post(f"/api/projects/{pid}/ai/codebook-review")
    assert res.status_code == 200, res.text
    out = res.json()
    assert [(p["action"], p["code_name"]) for p in out] == [
        ("describe", "Sleep"),
        ("rename", "Teamwrk"),
        ("merge", "Team work"),
    ]
    assert out[2]["target_code_name"] == "Teamwrk"
    sent = {c.path: c for c in fake.reviewed}
    assert set(sent) == {"Sleep", "Teamwrk", "Team work", "Team work / Handover"}
    assert sent["Teamwrk"].examples == [TEXT[46:69]]
    assert sent["Teamwrk"].reference_count == 1

    for proposal in out:
        res = client.post(f"/api/projects/{pid}/ai/codebook-review/apply", json=proposal)
        assert res.status_code == 200, res.text
    codes = {c["name"]: c for c in client.get(f"/api/projects/{pid}/codes").json()}
    assert codes["Sleep"]["description"] == "Talk about sleep and rest."
    assert "Teamwrk" not in codes and "Team work" not in codes
    assert codes["Teamwork"]["reference_count"] == 2
    assert codes["Handover"]["parent_id"] == codes["Teamwork"]["id"]

    log = client.get(f"/api/projects/{pid}/ai/audit").json()
    assert [e["detail"] for e in log] == [
        "Merged Team work into Teamwork",
        "Renamed Teamwrk to Teamwork",
        "Described Sleep: Talk about sleep and rest.",
        "3 proposals",
    ]
    assert log[-1]["model"] == "fake-model"

    bad = {"action": "merge", "code_id": codes["Sleep"]["id"]}
    res = client.post(f"/api/projects/{pid}/ai/codebook-review/apply", json=bad)
    assert res.status_code == 422


def test_audit_log_records_ai_work(client, fake, project):
    pid, doc = project["id"], project["doc"]
    client.post(f"/api/documents/{doc}/ai/summary")
    fake.suggestions = [_s("I sleep badly", "Sleep"), _s("Night shifts are hard", "Sleep")]
    out = client.post(f"/api/documents/{doc}/ai/suggestions", json={"allow_new_codes": False})
    first, second = out.json()
    client.post(f"/api/suggestions/{second['id']}/accept")
    client.post(f"/api/suggestions/{first['id']}/reject")

    log = client.get(f"/api/projects/{pid}/ai/audit").json()
    assert [(e["action"], e["document_name"], e["detail"]) for e in log] == [
        ("reject", "fg1.txt", "Sleep: “Night shifts are hard”"),
        ("accept", "fg1.txt", "Sleep: “I sleep badly”"),
        ("suggest_coding", "fg1.txt", "2 suggestions (existing codes only)"),
        ("summary", "fg1.txt", "Summarised the file"),
    ]

    res = client.get(f"/api/projects/{pid}/reports/ai-audit")
    assert res.status_code == 200
    assert 'filename="AI-ai-audit.csv"' in res.headers["content-disposition"]
    lines = res.content.decode("utf-8-sig").splitlines()
    assert lines[0] == "Time (UTC),Action,File,Detail,Model"
    assert lines[1].split(",")[1:] == ["Summary", "fg1.txt", "Summarised the file", "fake-model"]
    assert len(lines) == 5

    # The log is kept when the file is deleted.
    client.delete(f"/api/documents/{doc}")
    assert len(client.get(f"/api/projects/{pid}/ai/audit").json()) == 4
    assert client.get("/api/projects/999/ai/audit").status_code == 404


class _Block:
    def __init__(self, text):
        self.type, self.text = "text", text


class _Message:
    def __init__(self, text, stop_reason="end_turn"):
        self.content = [_Block(text)]
        self.stop_reason = stop_reason


class _Stream:
    def __init__(self, message, sent):
        self.message, self.sent = message, sent

    def __call__(self, **kwargs):
        self.sent.update(kwargs)
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


def _service(monkeypatch, message):
    from app.ai import ClaudeService

    service = ClaudeService(Settings(ai_enabled=True, anthropic_api_key="k"))
    sent = {}
    monkeypatch.setattr(service._client.beta.messages, "stream", _Stream(message, sent))
    return service, sent


def test_claude_service_request_and_parsing(monkeypatch):
    from app.ai import CodebookEntry

    item = {"quote": "q", "code_name": "Sleep", "is_new_code": False, "rationale": "r"}
    payload = json.dumps({"suggestions": [item]})
    service, sent = _service(monkeypatch, _Message(payload))
    out = service.suggest_codes("a.txt", "text", [CodebookEntry("Sleep", "Rest")], False)
    assert out == [RawSuggestion(quote="q", code_name="Sleep", is_new_code=False, rationale="r")]
    assert sent["model"] == "claude-opus-5-5"
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["fallbacks"] == "default"
    assert "- Sleep: Rest" in sent["messages"][0]["content"]
    assert "Never invent a code" in sent["messages"][0]["content"]


def test_claude_service_sentiment(monkeypatch):
    item = {"quote": "q", "sentiment": "Very negative", "rationale": "r"}
    service, sent = _service(monkeypatch, _Message(json.dumps({"passages": [item]})))
    assert service.classify_sentiment("a.txt", "text") == [
        RawSentiment(quote="q", sentiment="Very negative", rationale="r")
    ]
    schema = sent["output_config"]["format"]["schema"]
    assert schema["$defs"]["RawSentiment"]["properties"]["sentiment"]["enum"][0] == "Very negative"

    bad = {"quote": "q", "sentiment": "Neutral", "rationale": "r"}
    service, _ = _service(monkeypatch, _Message(json.dumps({"passages": [bad]})))
    with pytest.raises(AIError, match="could not be read"):
        service.classify_sentiment("a.txt", "text")


def test_claude_service_codebook_review(monkeypatch):
    from app.ai import ReviewCode

    item = {
        "action": "rename",
        "code_id": 3,
        "target_code_id": 0,
        "new_name": "Teamwork",
        "description": "",
        "rationale": "typo",
    }
    service, sent = _service(monkeypatch, _Message(json.dumps({"proposals": [item]})))
    out = service.review_codebook([ReviewCode(3, "Teamwrk", "", 2, ["the team pulls"])])
    assert out[0].new_name == "Teamwork"
    prompt = sent["messages"][0]["content"]
    assert '<code id="3" path="Teamwrk" passages="2">' in prompt
    assert "example: the team pulls" in prompt


@pytest.mark.parametrize(
    ("message", "error"),
    [
        (_Message("", "refusal"), "declined"),
        (_Message("{", "max_tokens"), "cut off"),
        (_Message("not json"), "could not be read"),
    ],
)
def test_claude_service_errors(monkeypatch, message, error):
    service, _ = _service(monkeypatch, message)
    with pytest.raises(AIError, match=error):
        service.summarize("a.txt", "text")
