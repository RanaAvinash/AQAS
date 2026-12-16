from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _now() -> datetime:
    return datetime.now(UTC)


case_documents = Table(
    "case_documents",
    Base.metadata,
    Column("case_id", ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True),
    Column("document_id", ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
)


class Project(Base):
    """A research project: the container for files, codes, cases and memos."""

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    documents: Mapped[list["Document"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    codes: Mapped[list["Code"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    classifications: Mapped[list["Classification"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    memos: Mapped[list["Memo"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    sets: Mapped[list["ItemSet"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    cases: Mapped[list["Case"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    ai_events: Mapped[list["AIEvent"]] = relationship(cascade="all, delete-orphan")


class Document(Base):
    """An imported file. ``content`` is the extracted plain text that coding anchors to."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_path: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # Audio and video only: "", "running", "done" or "failed", with any error message.
    transcript_status: Mapped[str] = mapped_column(String(16), default="", server_default="")
    transcript_error: Mapped[str] = mapped_column(Text, default="", server_default="")

    project: Mapped[Project] = relationship(back_populates="documents")
    segments: Mapped[list["TranscriptSegment"]] = relationship(
        cascade="all, delete-orphan", order_by="TranscriptSegment.position"
    )
    references: Mapped[list["CodedReference"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    cases: Mapped[list["Case"]] = relationship(secondary=case_documents, back_populates="documents")
    annotations: Mapped[list["Annotation"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    case_references: Mapped[list["CaseReference"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    summary: Mapped["DocumentSummary | None"] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    suggestions: Mapped[list["CodeSuggestion"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    memo: Mapped["Memo | None"] = relationship(back_populates="document")
    set_memberships: Mapped[list["SetMember"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    links: Mapped[list["SeeAlsoLink"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        foreign_keys="SeeAlsoLink.document_id",
    )
    incoming_links: Mapped[list["SeeAlsoLink"]] = relationship(
        back_populates="target",
        cascade="all, delete-orphan",
        foreign_keys="SeeAlsoLink.target_document_id",
    )


class Code(Base):
    """A code (theme) in a project's hierarchical codebook."""

    __tablename__ = "codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("codes.id", ondelete="CASCADE"), index=True, default=None
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(7), default="#4f7cac")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    project: Mapped[Project] = relationship(back_populates="codes")
    parent: Mapped["Code | None"] = relationship(remote_side=[id], back_populates="children")
    children: Mapped[list["Code"]] = relationship(
        back_populates="parent", cascade="all, delete-orphan"
    )
    references: Mapped[list["CodedReference"]] = relationship(
        back_populates="code", cascade="all, delete-orphan"
    )
    memo: Mapped["Memo | None"] = relationship(back_populates="code")
    suggestions: Mapped[list["CodeSuggestion"]] = relationship(
        back_populates="code", cascade="all, delete-orphan"
    )
    set_memberships: Mapped[list["SetMember"]] = relationship(
        back_populates="code", cascade="all, delete-orphan"
    )


class CodedReference(Base):
    """A span of a document's text coded at a code.

    ``start`` and ``end`` are offsets in Unicode code points into
    ``Document.content``; ``end`` is exclusive.
    """

    __tablename__ = "coded_references"

    id: Mapped[int] = mapped_column(primary_key=True)
    code_id: Mapped[int] = mapped_column(ForeignKey("codes.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[str] = mapped_column(String(32), default="human")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    code: Mapped[Code] = relationship(back_populates="references")
    document: Mapped[Document] = relationship(back_populates="references")


ATTRIBUTE_TYPES = ("text", "number", "date")


class Classification(Base):
    """A kind of case (e.g. Participant, Organisation) and the attributes it has."""

    __tablename__ = "classifications"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))

    project: Mapped[Project] = relationship(back_populates="classifications")
    attributes: Mapped[list["Attribute"]] = relationship(
        back_populates="classification",
        cascade="all, delete-orphan",
        order_by="Attribute.position",
    )
    cases: Mapped[list["Case"]] = relationship(back_populates="classification")


class Attribute(Base):
    __tablename__ = "attributes"
    __table_args__ = (UniqueConstraint("classification_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    classification_id: Mapped[int] = mapped_column(
        ForeignKey("classifications.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(16), default="text")
    position: Mapped[int] = mapped_column(Integer, default=0)

    classification: Mapped[Classification] = relationship(back_populates="attributes")
    values: Mapped[list["AttributeValue"]] = relationship(
        back_populates="attribute", cascade="all, delete-orphan"
    )


class Case(Base):
    """A unit of analysis, such as a participant, linked to the files about it."""

    __tablename__ = "cases"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    classification_id: Mapped[int | None] = mapped_column(
        ForeignKey("classifications.id", ondelete="SET NULL"), index=True, default=None
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    project: Mapped[Project] = relationship(back_populates="cases")
    classification: Mapped[Classification | None] = relationship(back_populates="cases")
    values: Mapped[list["AttributeValue"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    documents: Mapped[list[Document]] = relationship(
        secondary=case_documents, back_populates="cases", order_by="Document.name"
    )
    memo: Mapped["Memo | None"] = relationship(back_populates="case")
    references: Mapped[list["CaseReference"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    set_memberships: Mapped[list["SetMember"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )


class AttributeValue(Base):
    __tablename__ = "attribute_values"

    case_id: Mapped[int] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True
    )
    attribute_id: Mapped[int] = mapped_column(
        ForeignKey("attributes.id", ondelete="CASCADE"), primary_key=True
    )
    value: Mapped[str] = mapped_column(Text)

    case: Mapped[Case] = relationship(back_populates="values")
    attribute: Mapped[Attribute] = relationship(back_populates="values")


class Memo(Base):
    """A researcher's note. It can stand alone or be linked to one file, code or case;
    each item has at most one linked memo. Deleting the item unlinks the memo."""

    __tablename__ = "memos"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), unique=True, default=None
    )
    code_id: Mapped[int | None] = mapped_column(
        ForeignKey("codes.id", ondelete="SET NULL"), unique=True, default=None
    )
    case_id: Mapped[int | None] = mapped_column(
        ForeignKey("cases.id", ondelete="SET NULL"), unique=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    project: Mapped[Project] = relationship(back_populates="memos")
    document: Mapped[Document | None] = relationship(back_populates="memo")
    code: Mapped[Code | None] = relationship(back_populates="memo")
    case: Mapped[Case | None] = relationship(back_populates="memo")


class Annotation(Base):
    """A comment on a span of a document's text (code point offsets, end exclusive)."""

    __tablename__ = "annotations"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    document: Mapped[Document] = relationship(back_populates="annotations")


class ItemSet(Base):
    """A named, hand-picked group of files, codes and cases (a static set).

    Sets let researchers scope later queries to, say, "Night-shift interviews"."""

    __tablename__ = "sets"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")

    project: Mapped[Project] = relationship(back_populates="sets")
    members: Mapped[list["SetMember"]] = relationship(
        back_populates="item_set", cascade="all, delete-orphan"
    )


class SetMember(Base):
    """One item in a set; exactly one of document_id, code_id, case_id is set."""

    __tablename__ = "set_members"
    __table_args__ = (
        UniqueConstraint("set_id", "document_id"),
        UniqueConstraint("set_id", "code_id"),
        UniqueConstraint("set_id", "case_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    set_id: Mapped[int] = mapped_column(ForeignKey("sets.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), default=None
    )
    code_id: Mapped[int | None] = mapped_column(
        ForeignKey("codes.id", ondelete="CASCADE"), default=None
    )
    case_id: Mapped[int | None] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"), default=None
    )

    item_set: Mapped[ItemSet] = relationship(back_populates="members")
    document: Mapped[Document | None] = relationship(back_populates="set_memberships")
    code: Mapped[Code | None] = relationship(back_populates="set_memberships")
    case: Mapped[Case | None] = relationship(back_populates="set_memberships")


class SeeAlsoLink(Base):
    """A link from a passage in one file to another file, or to a passage in it."""

    __tablename__ = "see_also_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    target_document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    target_start: Mapped[int | None] = mapped_column(Integer, default=None)
    target_end: Mapped[int | None] = mapped_column(Integer, default=None)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    document: Mapped[Document] = relationship(back_populates="links", foreign_keys=[document_id])
    target: Mapped[Document] = relationship(
        back_populates="incoming_links", foreign_keys=[target_document_id]
    )


class CaseReference(Base):
    """A span of a document coded at a case, e.g. one speaker's turns in a focus group.

    Whole-file membership is ``case_documents``; this is for parts of files.
    Offsets are code points into ``Document.content``, end exclusive.
    """

    __tablename__ = "case_references"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    case: Mapped[Case] = relationship(back_populates="references")
    document: Mapped[Document] = relationship(back_populates="case_references")


class DocumentSummary(Base):
    """An AI-written summary of a file, kept until it is regenerated or the file deleted."""

    __tablename__ = "document_summaries"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), unique=True
    )
    summary: Mapped[str] = mapped_column(Text)
    # Newline-separated, so the table stays portable across databases.
    key_points: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    document: Mapped[Document] = relationship(back_populates="summary")


class CodeSuggestion(Base):
    """A passage the AI proposes to code, waiting for a person to accept or reject it.

    ``code_id`` is set for an existing code; ``new_code_name`` for a code that would be
    created on acceptance. ``kind`` is "codes" for thematic suggestions or "sentiment",
    whose new codes are created under a root "Sentiment" code. Offsets are code points
    into ``Document.content``.
    """

    __tablename__ = "code_suggestions"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    code_id: Mapped[int | None] = mapped_column(
        ForeignKey("codes.id", ondelete="CASCADE"), index=True, nullable=True
    )
    new_code_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    kind: Mapped[str] = mapped_column(String(16), default="codes", server_default="codes")
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    rationale: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="pending")
    model: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    document: Mapped[Document] = relationship(back_populates="suggestions")
    code: Mapped["Code | None"] = relationship(back_populates="suggestions")


class AIEvent(Base):
    """One entry in the AI audit log: what was asked of or done with AI, and when.

    ``document_name`` is copied, not linked, so the log survives deleting the file.
    """

    __tablename__ = "ai_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    action: Mapped[str] = mapped_column(String(32))
    document_name: Mapped[str] = mapped_column(String(255), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TranscriptSegment(Base):
    """A timed stretch of an audio or video transcript.

    ``start``/``end`` are code point offsets into ``Document.content``; ``start_ms`` and
    ``end_ms`` are the matching times in the recording.
    """

    __tablename__ = "transcript_segments"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(100), default="")
