import pytest

from app.queries import difference, intersect, word_frequency, words

TEXT = (
    "Ana: Night shifts are hard and the pay is low.\n"
    "Ben: I like day shifts. Shifts with friends are fine.\n"
    "Ana: My manager doesn't listen."
)


def test_words_handles_apostrophes_and_scripts():
    assert words("Don’t stop — well-being, 42 Ärzte!") == ["don't", "stop", "well-being", "ärzte"]


def test_word_frequency_counts_and_spread():
    total, top = word_frequency(
        ["Shifts shifts pay", "pay shifts the"], min_length=3, stop_words={"the"}, limit=2
    )
    assert total == 5
    assert top == [("shifts", 3, 2), ("pay", 2, 2)]


def test_span_operations():
    assert intersect([(0, 10), (20, 30)], [(5, 25)]) == [(5, 10), (20, 25)]
    assert difference([(0, 10), (20, 30)], [(5, 25)]) == [(0, 5), (25, 30)]
    assert difference([(0, 10)], [(2, 3), (5, 6)]) == [(0, 2), (3, 5), (6, 10)]


def _span(phrase):
    start = TEXT.index(phrase)
    return start, start + len(phrase)


@pytest.fixture
def project(client):
    pid = client.post("/api/projects", json={"name": "Shift work"}).json()["id"]
    files = [
        ("files", ("fg1.txt", TEXT.encode(), "text/plain")),
        ("files", ("notes.txt", b"Pay pay pay. Nothing else here.", "text/plain")),
    ]
    docs = client.post(f"/api/projects/{pid}/documents", files=files).json()["imported"]
    doc = next(d["id"] for d in docs if d["name"] == "fg1.txt")

    def code(name, parent=None):
        return client.post(
            f"/api/projects/{pid}/codes", json={"name": name, "parent_id": parent}
        ).json()["id"]

    def apply(code_id, phrase):
        start, end = _span(phrase)
        client.post(
            f"/api/documents/{doc}/code", json={"code_id": code_id, "start": start, "end": end}
        )

    work = code("Working conditions")
    hours = code("Hours", work)
    money = code("Pay", work)
    feeling = code("Negative")
    apply(hours, "Night shifts are hard")
    apply(money, "the pay is low")
    apply(hours, "I like day shifts")
    apply(feeling, "Night shifts are hard and the pay is low.")
    apply(feeling, "My manager doesn't listen.")

    role = client.post(
        f"/api/projects/{pid}/classifications",
        json={"name": "Person", "attributes": [{"name": "Shift"}]},
    ).json()
    attr = role["attributes"][0]["id"]
    cases = {}
    for name, shift in (("Ana", "Night"), ("Ben", "Day")):
        case = client.post(
            f"/api/projects/{pid}/cases", json={"name": name, "classification_id": role["id"]}
        ).json()["id"]
        client.put(f"/api/cases/{case}/values", json={str(attr): shift})
        cases[name] = case
    for name, phrase in (
        ("Ana", "Ana: Night shifts are hard and the pay is low."),
        ("Ben", "Ben: I like day shifts. Shifts with friends are fine."),
        ("Ana", "Ana: My manager doesn't listen."),
    ):
        start, end = _span(phrase)
        client.post(
            f"/api/documents/{doc}/case-code",
            json={"case_id": cases[name], "start": start, "end": end},
        )
    return {
        "id": pid,
        "doc": doc,
        "codes": {"work": work, "hours": hours, "pay": money, "negative": feeling},
        "cases": cases,
        "attr": attr,
    }


def _coding(client, project, **body):
    return client.post(f"/api/projects/{project['id']}/queries/coding", json=body)


def _texts(res):
    assert res.status_code == 200, res.text
    return [p["text"] for p in res.json()["passages"]]


def test_coding_query_and_or_not(client, project):
    c = project["codes"]
    assert _texts(_coding(client, project, all_of=[c["hours"], c["negative"]])) == [
        "Night shifts are hard"
    ]
    assert _texts(_coding(client, project, any_of=[c["pay"], c["hours"]])) == [
        "Night shifts are hard",
        "the pay is low",
        "I like day shifts",
    ]
    assert _texts(_coding(client, project, all_of=[c["negative"]], none_of=[c["work"]])) == [
        " and ",
        ".",
        "My manager doesn't listen.",
    ]


def test_coding_query_subcodes_toggle(client, project):
    work = project["codes"]["work"]
    assert len(_texts(_coding(client, project, all_of=[work]))) == 3
    assert _texts(_coding(client, project, all_of=[work], include_subcodes=False)) == []


def test_coding_query_scoped_by_case_and_attribute(client, project):
    c, cases = project["codes"], project["cases"]
    res = _coding(client, project, any_of=[c["hours"]], case_ids=[cases["Ben"]])
    assert _texts(res) == ["I like day shifts"]
    res = _coding(
        client, project, any_of=[c["hours"]], attribute_id=project["attr"], attribute_value="night"
    )
    assert _texts(res) == ["Night shifts are hard"]
    summary = res.json()
    assert (summary["passage_count"], summary["document_count"]) == (1, 1)
    assert summary["character_count"] == len("Night shifts are hard")


def test_coding_query_validation(client, project):
    assert _coding(client, project, none_of=[project["codes"]["pay"]]).status_code == 422
    assert _coding(client, project, all_of=[99999]).status_code == 422
    assert _coding(client, project, any_of=[1], attribute_id=project["attr"]).status_code == 422


def _freq(client, project, **body):
    res = client.post(f"/api/projects/{project['id']}/queries/word-frequency", json=body)
    assert res.status_code == 200, res.text
    return res.json()


def test_word_frequency_query(client, project):
    out = _freq(client, project, limit=3)
    assert [(w["word"], w["count"], w["document_count"]) for w in out["words"]] == [
        ("pay", 4, 2),
        ("shifts", 3, 1),
        ("ana", 2, 1),
    ]
    assert out["document_count"] == 2
    assert sum(w["percentage"] for w in out["words"]) < 100

    out = _freq(
        client, project, limit=2, extra_stop_words=["Ana", "Ben"], document_ids=[project["doc"]]
    )
    assert [w["word"] for w in out["words"]] == ["shifts", "day"]

    out = _freq(client, project, exclude_stop_words=False, min_length=1, limit=1)
    assert out["words"][0]["word"] in {"pay", "shifts", "are"}


def test_word_frequency_within_code_and_case(client, project):
    out = _freq(client, project, code_id=project["codes"]["work"])
    assert {w["word"] for w in out["words"]} == {"night", "shifts", "hard", "pay", "low", "day"}
    out = _freq(client, project, case_ids=[project["cases"]["Ben"]], extra_stop_words=["ben"])
    assert [w["word"] for w in out["words"]][:1] == ["shifts"]


def _matrix(client, project, **body):
    return client.post(f"/api/projects/{project['id']}/queries/matrix", json=body)


def _grid(res, metric="references"):
    assert res.status_code == 200, res.text
    return [[cell[metric] for cell in row] for row in res.json()["cells"]]


def test_matrix_codes_by_codes(client, project):
    c = project["codes"]
    res = _matrix(
        client,
        project,
        rows=[c["hours"], c["pay"]],
        column_kind="codes",
        column_ids=[c["negative"], c["work"]],
    )
    out = res.json()
    assert [r["label"] for r in out["rows"]] == ["Hours", "Pay"]
    assert [col["label"] for col in out["columns"]] == ["Negative", "Working conditions"]
    assert _grid(res) == [[1, 2], [1, 1]]
    assert _grid(res, "characters")[0][0] == len("Night shifts are hard")


def test_matrix_codes_by_cases_and_attribute(client, project):
    c, cases = project["codes"], project["cases"]
    res = _matrix(
        client,
        project,
        rows=[c["hours"], c["negative"]],
        column_kind="cases",
        column_ids=[cases["Ana"], cases["Ben"]],
    )
    assert [col["label"] for col in res.json()["columns"]] == ["Ana", "Ben"]
    assert _grid(res) == [[1, 1], [2, 0]]

    res = _matrix(
        client,
        project,
        rows=[c["hours"]],
        column_kind="attribute",
        column_attribute_id=project["attr"],
    )
    assert [(col["label"], col["value"]) for col in res.json()["columns"]] == [
        ("Day", "Day"),
        ("Night", "Night"),
    ]
    assert _grid(res) == [[1, 1]]


def test_matrix_respects_scope_and_subcodes(client, project):
    c, cases = project["codes"], project["cases"]
    res = _matrix(
        client,
        project,
        rows=[c["work"]],
        column_kind="codes",
        column_ids=[c["negative"]],
        include_subcodes=False,
    )
    assert _grid(res) == [[0]]
    res = _matrix(
        client,
        project,
        rows=[c["work"]],
        column_kind="codes",
        column_ids=[c["work"]],
        case_ids=[cases["Ben"]],
    )
    assert _grid(res) == [[1]]


def test_matrix_validation(client, project):
    c = project["codes"]
    assert _matrix(client, project, rows=[], column_kind="codes", column_ids=[1]).status_code == 422
    assert _matrix(client, project, rows=[c["pay"]], column_kind="codes").status_code == 422
    assert _matrix(client, project, rows=[c["pay"]], column_kind="attribute").status_code == 422
    res = _matrix(client, project, rows=[c["pay"]], column_kind="cases", column_ids=[99999])
    assert res.status_code == 422


def test_code_summary(client, project):
    c = project["codes"]
    res = client.post(f"/api/projects/{project['id']}/queries/code-summary", json={})
    assert res.status_code == 200, res.text
    rows = {r["name"]: r for r in res.json()}
    assert [r["name"] for r in res.json()] == ["Hours", "Negative", "Pay", "Working conditions"]
    assert (rows["Hours"]["references"], rows["Hours"]["documents"]) == (2, 1)
    assert rows["Working conditions"]["references"] == 0
    assert rows["Hours"]["parent_id"] == c["work"]

    res = client.post(
        f"/api/projects/{project['id']}/queries/code-summary",
        json={"include_subcodes": True, "case_ids": [project["cases"]["Ana"]]},
    )
    rows = {r["name"]: r for r in res.json()}
    assert rows["Working conditions"]["references"] == 2
    assert rows["Hours"]["characters"] == len("Night shifts are hard")


def test_code_coverage(client, project):
    res = client.post(
        f"/api/projects/{project['id']}/queries/code-coverage",
        json={"code_id": project["codes"]["work"]},
    )
    assert res.status_code == 200, res.text
    rows = {r["document_name"]: r for r in res.json()}
    coded = len("Night shifts are hard") + len("the pay is low") + len("I like day shifts")
    assert rows["fg1.txt"]["characters"] == coded
    assert rows["fg1.txt"]["coverage"] == round(100 * coded / len(TEXT), 2)
    assert rows["notes.txt"]["coverage"] == 0.0
    bad = client.post(
        f"/api/projects/{project['id']}/queries/code-coverage", json={"code_id": 99999}
    )
    assert bad.status_code == 422
