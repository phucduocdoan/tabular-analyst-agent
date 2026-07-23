from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from db.engine import AsyncSessionLocal
from db.models import FileIndexStatus


async def upsert_status(
    session_id: str,
    filename: str,
    status: str,
    error_msg: str | None = None,
) -> None:
    stmt = pg_insert(FileIndexStatus).values(
        session_id=session_id,
        filename=filename,
        status=status,
        error_msg=error_msg,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["session_id", "filename"],
        set_={"status": stmt.excluded.status, "error_msg": stmt.excluded.error_msg},
    )
    async with AsyncSessionLocal() as session:
        await session.execute(stmt)
        await session.commit()


async def list_for_session(session_id: str) -> list[dict]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(
                FileIndexStatus.filename,
                FileIndexStatus.status,
                FileIndexStatus.error_msg,
                FileIndexStatus.updated_at,
            )
            .where(FileIndexStatus.session_id == session_id)
            .order_by(FileIndexStatus.filename)
        )
        return [
            {
                "filename": row.filename,
                "status": row.status,
                "error_msg": row.error_msg,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            }
            for row in result
        ]


async def delete_session(session_id: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(FileIndexStatus).where(FileIndexStatus.session_id == session_id)
        )
        await session.commit()
