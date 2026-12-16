# ruff: noqa: E501  (inline QDA-XML samples)
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.qdpx import NS

A = "Ana: Nights are exhausting. I sleep badly.\nBen: The team pulls together."
B = "Facilitator: What would help?\nAna: Fewer nights. Better pay — ça va."


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}", storage_dir=tmp_path / "storage"
    )
    with TestClient(create_app(settings)) as c:
        yield c


def _span(text, part):
    start = text.index(part)
    return start, start + len(part)


@pytest.fixture
def project(client):
    """A project using every kind of item that QDPX can carry."""
    pid = client.post("/api/projects", json={"name": "Nurses", "description": "Pilot"}).json()["id"]
    files = [
        ("files", ("a.txt", A.encode(), "text/plain")),
        ("files", ("b.txt", B.encode(), "text/plain")),
    ]
    a, b = [
        d["id"]
        for d in client.post(f"/api/projects/{pid}/documents", files=files).json()["imported"]
    ]

    def code(name, parent=None, description="", color=None):
        body = {"name": name, "parent_id": parent, "description": description}
        if color:
            body["color"] = color
        return client.post(f"/api/projects/{pid}/codes", json=body).json()["id"]

    work = code("Work", description="Talk about work", color="#aa3300")
    nights = code("Nights", work)
    team = code("Teamwork")

    def coding(doc, code_id, text, part, coder="human"):
        start, end = _span(text, part)
        body = {"code_id": code_id, "start": start, "end": end, "coder": coder}
        assert client.post(f"/api/documents/{doc}/code", json=body).status_code == 201

    coding(a, nights, A, "Nights are exhausting.")
    coding(a, nights, A, "Nights are exhausting.", coder="Priya")
    coding(a, team, A, "The team pulls together.")
    coding(b, nights, B, "Fewer nights.")
    coding(b, work, B, "Better pay — ça va.", coder="Tom")

    k = client.post(
        f"/api/projects/{pid}/classifications",
        json={
            "name": "Participant",
            "attributes": [{"name": "Age", "type": "number"}, {"name": "Ward"}],
        },
    ).json()
    age, ward = [x["id"] for x in k["attributes"]]
    ana = client.post(
        f"/api/projects/{pid}/cases",
        json={
            "name": "Ana",
            "description": "Nurse",
            "classification_id": k["id"],
            "document_ids": [a],
        },
    ).json()["id"]
    client.put(f"/api/cases/{ana}/values", json={str(age): "34", str(ward): "ICU"})
    start, end = _span(B, "Ana: Fewer nights.")
    client.post(f"/api/documents/{b}/case-code", json={"case_id": ana, "start": start, "end": end})

    client.post(f"/api/projects/{pid}/memos", json={"title": "Ideas", "body": "Look at pay."})
    client.post(
        f"/api/projects/{pid}/memos",
        json={
            "title": "About nights",
            "body": "Core theme.",
            "link": {"type": "code", "id": nights},
        },
    )
    client.post(
        f"/api/projects/{pid}/memos",
        json={"title": "File A", "body": "First group.", "link": {"type": "document", "id": a}},
    )
    start, end = _span(A, "I sleep badly.")
    client.post(
        f"/api/documents/{a}/annotations", json={"start": start, "end": end, "body": "Ask more"}
    )
    s = client.post(f"/api/projects/{pid}/sets", json={"name": "Core", "description": "Key"}).json()
    client.post(
        f"/api/sets/{s['id']}/members",
        json=[{"type": "document", "id": b}, {"type": "code", "id": team}],
    )
    start, end = _span(A, "The team pulls together.")
    t_start, t_end = _span(B, "Better pay — ça va.")
    client.post(
        f"/api/documents/{a}/links",
        json={
            "start": start,
            "end": end,
            "target_document_id": b,
            "target_start": t_start,
            "target_end": t_end,
            "note": "Contrast",
        },
    )
    client.post(f"/api/documents/{a}/links", json={"start": 0, "end": 3, "target_document_id": b})
    return pid


def _export(client, pid):
    res = client.get(f"/api/projects/{pid}/export/qdpx")
    assert res.status_code == 200, res.text
    assert res.headers["content-disposition"] == 'attachment; filename="Nurses.qdpx"'
    return res.content


def _import(client, data, name="p.qdpx"):
    return client.post("/api/import/qdpx", files={"file": (name, data, "application/zip")})


def _snapshot(client, pid):
    """Everything the round trip should preserve, keyed by names rather than ids."""
    docs = {d["id"]: d["name"] for d in client.get(f"/api/projects/{pid}/documents").json()}
    content = {i: client.get(f"/api/documents/{i}").json()["content"] for i in docs}
    codes = client.get(f"/api/projects/{pid}/codes").json()
    code_name = {c["id"]: c["name"] for c in codes}
    tree = sorted(
        (c["name"], code_name.get(c["parent_id"], ""), c["description"], c["color"]) for c in codes
    )
    refs = sorted(
        (docs[i], code_name[r["code_id"]], content[i][r["start"] : r["end"]], r["created_by"])
        for i in docs
        for r in client.get(f"/api/documents/{i}/references").json()
    )
    ks = client.get(f"/api/projects/{pid}/classifications").json()
    attr = {a["id"]: (k["name"], a["name"], a["type"]) for k in ks for a in k["attributes"]}
    cases = []
    for c in client.get(f"/api/projects/{pid}/cases").json():
        passages = sorted(
            (docs[r["document_id"]], content[r["document_id"]][r["start"] : r["end"]])
            for i in docs
            for r in client.get(f"/api/documents/{i}/case-references").json()
            if r["case_id"] == c["id"]
        )
        cases.append(
            (
                c["name"],
                c["description"],
                sorted((attr[int(k)], v) for k, v in c["values"].items()),
                sorted(docs[i] for i in c["document_ids"]),
                passages,
            )
        )
    memos = sorted(
        (m["title"], m["body"], m["link"]["type"] if m["link"] else None, m["link_name"])
        for m in client.get(f"/api/projects/{pid}/memos").json()
    )
    notes = sorted(
        (docs[n["document_id"]], content[n["document_id"]][n["start"] : n["end"]], n["body"])
        for n in client.get(f"/api/projects/{pid}/annotations").json()
    )
    sets = sorted(
        (s["name"], s["description"], sorted((m["type"], m["name"]) for m in s["members"]))
        for s in client.get(f"/api/projects/{pid}/sets").json()
    )
    links = sorted(
        (
            docs[i],
            content[i][x["start"] : x["end"]],
            x["target_document_name"],
            x["target_text"],
            x["note"],
        )
        for i in docs
        for x in client.get(f"/api/documents/{i}/links").json()
    )
    return {
        "docs": sorted((docs[i], content[i]) for i in docs),
        "codes": tree,
        "refs": refs,
        "cases": cases,
        "memos": memos,
        "annotations": notes,
        "sets": sets,
        "links": links,
    }


def test_export_structure(client, project):
    data = _export(client, project)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        xml = z.read("project.qde").decode()
        sources = [n for n in names if n.startswith("sources/")]
        assert len(sources) == 2
        assert sorted(z.read(n).decode() for n in sources) == sorted([A, B])
    assert f'xmlns="{NS}"' in xml
    assert 'name="Nurses"' in xml and 'origin="AQAS"' in xml
    assert '<User guid="' in xml and 'name="Priya"' in xml
    assert 'typeOfVariable="Float"' in xml and "<FloatValue>34</FloatValue>" in xml
    assert "<Description>Classification: Participant</Description>" in xml
    assert 'color="#AA3300"' in xml
    assert 'plainTextPath="internal://' in xml


def test_round_trip_keeps_everything(client, project):
    before = _snapshot(client, project)
    res = _import(client, _export(client, project))
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["project"]["name"] == "Nurses"
    assert body["project"]["description"] == "Pilot"
    assert body["warnings"] == []
    assert body["counts"]["files"] == 2 and body["counts"]["codes"] == 3
    after = _snapshot(client, body["project"]["id"])
    for key in before:
        if key == "memos":
            continue
        assert after[key] == before[key], key
    assert after["memos"] == before["memos"]


def test_import_from_other_software(client):
    """CRLF text, inline notes, whole-file coding, case defined by a code, unknown refs."""
    g = {
        k: f"00000000-0000-0000-0000-{i:012d}"
        for i, k in enumerate(
            [
                "u",
                "c1",
                "c2",
                "s1",
                "s2",
                "sel1",
                "sel2",
                "sel3",
                "n1",
                "n2",
                "v1",
                "v2",
                "case",
                "set",
                "pdf",
                "audio",
                "case2",
                "rsel",
            ]
        )
    }
    text = "Line one.\r\nLine two is longer.\r\nThird."
    qde = f"""<?xml version="1.0" encoding="utf-8"?>
<Project xmlns="{NS}" name="From elsewhere">
  <Users><User guid="{g["u"]}" name="Maria"/></Users>
  <CodeBook><Codes>
    <Code guid="{g["c1"]}" name="Theme" isCodable="true" color="#0A0">
      <NoteRef targetGUID="{g["n1"]}"/>
      <Code guid="{g["c2"]}" name="Theme" isCodable="true"/>
    </Code>
  </Codes></CodeBook>
  <Variables>
    <Variable guid="{g["v1"]}" name="Age" typeOfVariable="Integer"/>
    <Variable guid="{g["v2"]}" name="Senior" typeOfVariable="Boolean"/>
  </Variables>
  <Cases>
    <Case guid="{g["case"]}" name="Maria">
      <CodeRef targetGUID="{g["c2"]}"/>
      <VariableValue><VariableRef targetGUID="{g["v1"]}"/><IntegerValue>41</IntegerValue></VariableValue>
      <VariableValue><VariableRef targetGUID="{g["v2"]}"/><BooleanValue>true</BooleanValue></VariableValue>
      <SourceRef targetGUID="{g["s1"]}"/>
    </Case>
    <Case guid="{g["case2"]}" name="Maria"/>
  </Cases>
  <Sources>
    <TextSource guid="{g["s1"]}" name="Interview.docx" plainTextPath="internal://{g["s1"]}.txt">
      <PlainTextSelection guid="{g["sel1"]}" startPosition="11" endPosition="30">
        <Coding guid="{g["rsel"]}" creatingUser="{g["u"]}"><CodeRef targetGUID="{g["c2"]}"/></Coding>
        <NoteRef targetGUID="{g["n2"]}"/>
      </PlainTextSelection>
      <PlainTextSelection guid="{g["sel2"]}" startPosition="5" endPosition="999"/>
      <PlainTextSelection guid="{g["sel3"]}" startPosition="0" endPosition="4">
        <Coding guid="{g["set"]}"><CodeRef targetGUID="{g["audio"]}"/></Coding>
      </PlainTextSelection>
    </TextSource>
    <TextSource guid="{g["s2"]}" name="Notes"><PlainTextContent>Short text.</PlainTextContent>
      <Coding guid="{g["pdf"]}" creatingUser="{g["u"]}"><CodeRef targetGUID="{g["c1"]}"/></Coding>
    </TextSource>
    <PDFSource guid="{g["pdf"]}" name="Report.pdf">
      <PDFSelection guid="{g["v1"]}" page="1" firstX="0" firstY="0" secondX="1" secondY="1"/>
      <Representation guid="{g["rsel"]}" name="Report"><PlainTextContent>PDF words.</PlainTextContent></Representation>
    </PDFSource>
    <AudioSource guid="{g["audio"]}" name="Call.mp3"/>
  </Sources>
  <Notes>
    <Note guid="{g["n1"]}" name="Theme memo"><PlainTextContent>What the theme means.</PlainTextContent></Note>
    <Note guid="{g["n2"]}" name="Comment"><PlainTextContent>Check this.</PlainTextContent></Note>
  </Notes>
</Project>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("project.qde", qde)
        z.writestr(f"sources/{g['s1']}.txt", text.encode("utf-8"))
    res = _import(client, buffer.getvalue())
    assert res.status_code == 201, res.text
    body = res.json()
    pid = body["project"]["id"]
    snap = _snapshot(client, pid)
    clean = text.replace("\r\n", "\n")
    assert snap["docs"] == [
        ("Interview.docx", clean),
        ("Notes", "Short text."),
        ("Report.pdf", "PDF words."),
    ]
    assert snap["codes"] == [
        ("Theme", "", "", "#00aa00"),
        ("Theme", "Theme", "", snap["codes"][1][3]),
    ]
    assert ("Interview.docx", "Theme", "Line two is longer.", "Maria") in snap["refs"]
    assert ("Notes", "Theme", "Short text.", "Maria") in snap["refs"]
    assert snap["annotations"] == [("Interview.docx", "Line two is longer.", "Check this.")]
    assert snap["memos"] == [("Theme memo", "What the theme means.", "code", "Theme")]
    maria = snap["cases"][0]
    assert maria[0] == "Maria"
    assert maria[2] == [
        (("Imported attributes", "Age", "number"), "41"),
        (("Imported attributes", "Senior", "text"), "true"),
    ]
    assert maria[3] == ["Interview.docx"]
    assert maria[4] == [("Interview.docx", "Line two is longer.")]
    assert [c[0] for c in snap["cases"]] == ["Maria", "Maria (2)"]
    warnings = " ".join(body["warnings"])
    assert "1 passage(s)" in warnings
    assert "1 audio files" in warnings and "1 PDF area selections" in warnings
    assert "1 codings to unknown codes" in warnings


def test_bare_qde_and_bad_files(client):
    qde = f'<Project xmlns="{NS}" name="Inline"><Sources><TextSource guid="00000000-0000-0000-0000-000000000001" name="t"><PlainTextContent>Hi</PlainTextContent></TextSource></Sources></Project>'
    res = _import(client, qde.encode(), "p.qde")
    assert res.status_code == 201, res.text
    assert res.json()["counts"] == {"files": 1}

    assert _import(client, b"not xml at all").status_code == 422
    assert "not a REFI-QDA" in _import(client, b"<Other/>").json()["detail"]

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("readme.txt", "hello")
    assert "No project.qde" in _import(client, buffer.getvalue()).json()["detail"]

    bomb = (
        '<?xml version="1.0"?><!DOCTYPE p [<!ENTITY a "aaaaaaaaaa">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
        f'<Project xmlns="{NS}" name="&b;"/>'
    )
    assert _import(client, bomb.encode()).status_code == 422
    names = [p["name"] for p in client.get("/api/projects").json()]
    assert names == ["Inline"]
