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
    cases: Mapped[list["Case"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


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

    project: Mapped[Project] = relationship(back_populates="documents")
    references: Mapped[list["CodedReference"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    cases: Mapped[list["Case"]] = relationship(secondary=case_documents, back_populates="documents")
    annotations: Mapped[list["Annotation"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    memo: Mapped["Memo | None"] = relationship(back_populates="document")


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
