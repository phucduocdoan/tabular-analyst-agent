from __future__ import annotations

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert

from db.engine import AsyncSessionLocal
from db.models import CsvCatalog


async def upsert(
    session_id: str,
    doc_id: str,
    csv_path: str,
    description: str,
    keywords: list[str],
    key_items: list[str],
    doc_text: str,
    embedding: list[float],
) -> None:
    stmt = pg_insert(CsvCatalog).values(
        session_id=session_id,
        doc_id=doc_id,
        csv_path=csv_path,
        description=description,
        keywords=keywords,
        key_items=key_items,
        doc_text=doc_text,
        embedding=embedding,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["session_id", "doc_id"],
        set_={
            "csv_path": stmt.excluded.csv_path,
            "description": stmt.excluded.description,
            "keywords": stmt.excluded.keywords,
            "key_items": stmt.excluded.key_items,
            "doc_text": stmt.excluded.doc_text,
            "embedding": stmt.excluded.embedding,
        },
    )
    async with AsyncSessionLocal() as session:
        await session.execute(stmt)
        await session.commit()


async def delete_session(session_id: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(CsvCatalog).where(CsvCatalog.session_id == session_id)
        )
        await session.commit()
