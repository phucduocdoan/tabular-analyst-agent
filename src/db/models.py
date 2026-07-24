from __future__ import annotations

import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import ARRAY, Text, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase):
    pass


class CsvCatalog(Base):
    __tablename__ = "csv_catalog"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(Text, index=True)
    doc_id: Mapped[str] = mapped_column(Text)
    csv_path: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    keywords: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    key_items: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    doc_text: Mapped[str] = mapped_column(Text, default="")
    embedding: Mapped[list[float]] = mapped_column(Vector(768))
    created_at: Mapped[datetime.datetime] = mapped_column(server_default=func.now())

    __table_args__ = (UniqueConstraint("session_id", "doc_id"),)


class FileIndexStatus(Base):
    __tablename__ = "file_index_status"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(Text, index=True)
    filename: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)  # "pending" | "ready" | "failed"
    error_msg: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (UniqueConstraint("session_id", "filename", name="uq_session_filename"),)
