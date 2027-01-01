from typing import List, Dict, Any
from database import db

async def ensure_punishments_table():
    async with db.pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS punishments (
                id SERIAL PRIMARY KEY,
                target_tg_id TEXT NOT NULL,
                punish_type TEXT NOT NULL,
                details TEXT NOT NULL,
                chat_title TEXT DEFAULT 'Неизвестный чат',
                created_at TIMESTAMP DEFAULT NOW()
            );
        """)
        await conn.execute("""
            ALTER TABLE punishments
            ADD COLUMN IF NOT EXISTS chat_title TEXT DEFAULT 'Неизвестный чат';
        """)

async def get_punishments(target_tg_id: str, limit: int = 25) -> List[Dict[str, Any]]:
    await ensure_punishments_table()
    async with db.pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT * FROM punishments
            WHERE target_tg_id = $1
            ORDER BY id DESC LIMIT $2;
            """,
            str(target_tg_id).strip(),
            limit,
        )
        return [dict(r) for r in rows]

async def count_punishments(target_tg_id: str) -> int:
    await ensure_punishments_table()
    async with db.pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT COUNT(*) FROM punishments WHERE target_tg_id = $1;",
            str(target_tg_id).strip(),
        )

async def clear_punishments(target_tg_id: str):
    await ensure_punishments_table()
    async with db.pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM punishments WHERE target_tg_id = $1;",
            str(target_tg_id).strip(),
        )
