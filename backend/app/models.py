from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _now() -> datetime:
    return datetime.now(UTC)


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
