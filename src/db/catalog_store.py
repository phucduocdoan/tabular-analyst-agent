from __future__ import annotations

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from db.engine import AsyncSessionLocal
from db.models import CsvCatalog


async def upsert(
    session_id: str,
    doc_id: str,
    csv_path: str,
    description: str,
    keywords: list[str],
    embedding: list[float],
) -> None:
    stmt = pg_insert(CsvCatalog).values(
        session_id=session_id,
        doc_id=doc_id,
        csv_path=csv_path,
        description=description,
        keywords=keywords,
        embedding=embedding,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["session_id", "doc_id"],
        set_={
            "csv_path": stmt.excluded.csv_path,
            "description": stmt.excluded.description,
            "keywords": stmt.excluded.keywords,
            "embedding": stmt.excluded.embedding,
        },
    )
    async with AsyncSessionLocal() as session:
        await session.execute(stmt)
        await session.commit()


async def search(
    session_id: str,
    query_embedding: list[float],
    top_k: int = 5,
) -> list[dict]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(
                CsvCatalog.csv_path,
                CsvCatalog.description,
                (1 - CsvCatalog.embedding.cosine_distance(query_embedding)).label("score"),
            )
            .where(CsvCatalog.session_id == session_id)
            .order_by(CsvCatalog.embedding.cosine_distance(query_embedding))
            .limit(top_k)
        )
        return [
            {"csv_path": row.csv_path, "description": row.description, "score": round(float(row.score), 3)}
            for row in result
        ]


async def delete_session(session_id: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(CsvCatalog).where(CsvCatalog.session_id == session_id)
        )
        await session.commit()
