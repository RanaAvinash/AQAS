"""Survey import: a spreadsheet of responses becomes cases, attributes and files.

Each row is a respondent (a case). Each column has a role:

- ``id``: the respondent's name or number, used as the case name (one column);
- ``attribute``: a closed question (age, ward, rating...), stored as a case attribute;
- ``open``: an open-ended question. Each becomes one file listing every respondent's
  answer under their name, and each answer is coded at the respondent's case, so
  queries can compare answers by attribute straight away;
- ``ignore``: left out.
"""

from dataclasses import dataclass
from datetime import date, datetime

from app.attributes import AttributeError_, infer_type

ROLES = ("id", "attribute", "open", "ignore")
OPEN_MIN_AVERAGE = 30  # characters; longer answers suggest an open-ended question
SAMPLES = 3


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


@dataclass
class Column:
    index: int
    name: str
    role: str
    type: str
    filled: int
    samples: list[str]


def suggest_columns(header: list[str], rows: list[list[object]]) -> list[Column]:
    """Guess each column's role from its values; the user can change any of them."""
    columns = []
    id_taken = False
    for index, name in enumerate(header):
        values = [_text(r[index]) for r in rows]
        present = [v for v in values if v]
        distinct = len(set(present))
        average = sum(len(v) for v in present) / len(present) if present else 0
        type_ = infer_type([r[index] for r in rows])
        if not present or not name:
            role = "ignore"
        elif not id_taken and distinct == len(rows) and average <= 40 and index == 0:
            role, id_taken = "id", True
        elif type_ == "text" and average >= OPEN_MIN_AVERAGE:
            role = "open"
        else:
            role = "attribute"
        columns.append(
            Column(
                index=index,
                name=name or f"Column {index + 1}",
                role=role,
                type=type_,
                filled=len(present),
                samples=[v if len(v) <= 80 else v[:79] + "…" for v in present[:SAMPLES]],
            )
        )
    return columns


@dataclass
class Answer:
    case_name: str
    start: int
    end: int


def answers_document(
    rows: list[list[object]], names: list[str], column: int
) -> tuple[str, list[Answer]]:
    """The text of one open question's file, and where each answer sits in it."""
    parts: list[str] = []
    answers: list[Answer] = []
    offset = 0
    for name, row in zip(names, rows, strict=True):
        answer = _text(row[column]).replace("\r\n", "\n").replace("\r", "\n")
        if not name or not answer:
            continue
        if parts:
            parts.append("\n\n")
            offset += 2
        heading = f"{name}:\n"
        parts.append(heading + answer)
        # Offsets are code points; Python string lengths already are.
        start = offset + len(heading)
        answers.append(Answer(name, start, start + len(answer)))
        offset = start + len(answer)
    return "".join(parts), answers


def check_roles(header: list[str], roles: dict[int, str]) -> int:
    """Validate the chosen roles and return the id column."""
    for index, role in roles.items():
        if not 0 <= index < len(header):
            raise AttributeError_(f"There is no column {index + 1}.")
        if role not in ROLES:
            raise AttributeError_(f"Unknown role {role!r}.")
    ids = [i for i, r in roles.items() if r == "id"]
    if len(ids) != 1:
        raise AttributeError_("Choose exactly one column that identifies the respondent.")
    if not any(r == "open" for r in roles.values()) and not any(
        r == "attribute" for r in roles.values()
    ):
        raise AttributeError_("Choose at least one question to import.")
    return ids[0]
