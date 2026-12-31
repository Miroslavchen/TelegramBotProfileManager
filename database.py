import asyncpg
import logging
from typing import Optional, List, Dict, Any
from config import DATABASE_URL, DEV_IDS

logger = logging.getLogger(__name__)

class Database:
    def __init__(self):
        self.pool: Optional[asyncpg.Pool] = None

    async def connect(self):
        if not DATABASE_URL:
            raise ValueError("Не указан DATABASE_URL!")
        self.pool = await asyncpg.create_pool(
            dsn=DATABASE_URL, min_size=1, max_size=10
        )
        await self.init_tables()
        logger.info("Подключено к PostgreSQL (Neon).")

    async def close(self):
        if self.pool:
            await self.pool.close()

    async def init_tables(self):
        async with self.pool.acquire() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id BIGINT PRIMARY KEY,
                    username TEXT,
                    full_name TEXT,
                    role TEXT NOT NULL DEFAULT 'guest',
                    editor_can_create BOOLEAN DEFAULT FALSE,
                    editor_can_delete BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMP DEFAULT NOW()
                );
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS forms (
                    id SERIAL PRIMARY KEY,
                    status TEXT NOT NULL DEFAULT 'pending',
                    media_type TEXT NOT NULL,
                    media_file_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    age_birth TEXT NOT NULL,
                    target_tg_id TEXT NOT NULL,
                    tags TEXT NOT NULL,
                    author_id BIGINT NOT NULL,
                    reject_reason TEXT,
                    created_at TIMESTAMP DEFAULT NOW(),
                    updated_at TIMESTAMP DEFAULT NOW()
                );
            """)
            try:
                await conn.execute("""
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_forms_unique_tg_id
                    ON forms (target_tg_id);
                """)
            except Exception as e:
                logger.warning(f"Индекс уникальности TG ID: {e}")

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS action_logs (
                    id SERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    form_id INT,
                    action_type TEXT NOT NULL,
                    details TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT NOW()
                );
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS pending_notifications (
                    chat_id BIGINT PRIMARY KEY,
                    message_id BIGINT NOT NULL,
                    count INT NOT NULL DEFAULT 1
                );
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS templates (
                    key TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL
                );
            """)

            tpls = [
                (
                    "admin_guide",
                    "📋 Шаблон заполнения для Админа/Владельца",
                    "1. Отправьте чёткое фото или видео.\n"
                    "2. Укажите имя или никнейм.\n"
                    "3. Укажите дату рождения (ДД.ММ.ГГГГ).\n"
                    "4. Укажите числовой ID Telegram аккаунта.\n"
                    "5. Укажите теги через запятую.",
                ),
                (
                    "editor_guide",
                    "✍️ Памятка для Редактора",
                    "Проверяйте корректность ID, тегов и даты рождения. Все правки записываются в историю.",
                ),
            ]
            for k, t, c in tpls:
                await conn.execute(
                    """
                    INSERT INTO templates (key, title, content)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (key) DO NOTHING;
                    """,
                    k,
                    t,
                    c,
                )

            for dev_id in DEV_IDS:
                await conn.execute(
                    """
                    INSERT INTO users (user_id, role)
                    VALUES ($1, 'dev')
                    ON CONFLICT (user_id) DO UPDATE SET role = 'dev';
                    """,
                    dev_id,
                )

    async def upsert_user(
        self, user_id: int, username: Optional[str], full_name: str
    ) -> Dict[str, Any]:
        def_role = "dev" if user_id in DEV_IDS else "guest"
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO users (user_id, username, full_name, role)
                VALUES ($1, $2, $3, $4)
                ON CONFLICT (user_id) DO UPDATE SET
                    username = EXCLUDED.username,
                    full_name = EXCLUDED.full_name,
                    role = CASE WHEN users.user_id = ANY($5::bigint[])
                           THEN 'dev' ELSE users.role END
                RETURNING *;
                """,
                user_id,
                username,
                full_name,
                def_role,
                DEV_IDS,
            )
            return dict(row)

    async def get_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM users WHERE user_id = $1;", user_id
            )
            return dict(row) if row else None

    async def set_user_role(
        self, target_id: int, new_role: str
    ) -> Dict[str, Any]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO users (user_id, role)
                VALUES ($1, $2)
                ON CONFLICT (user_id) DO UPDATE SET role = $2
                RETURNING *;
                """,
                target_id,
                new_role,
            )
            return dict(row)

    async def toggle_editor_perm(
        self, editor_id: int, perm_field: str
    ) -> Optional[bool]:
        if perm_field not in ("editor_can_create", "editor_can_delete"):
            return None
        async with self.pool.acquire() as conn:
            return await conn.fetchval(
                f"""
                UPDATE users
                SET {perm_field} = NOT {perm_field}
                WHERE user_id = $1
                RETURNING {perm_field};
                """,
                editor_id,
            )

    async def get_staff_by_roles(self, roles: List[str]) -> List[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM users WHERE role = ANY($1::text[]) ORDER BY created_at;",
                roles,
            )
            return [dict(r) for r in rows]

    async def create_form(
        self,
        media_type: str,
        media_file_id: str,
        name: str,
        age_birth: str,
        target_tg_id: str,
        tags: str,
        author_id: int,
        status: str = "pending",
    ) -> Dict[str, Any]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO forms (
                    media_type, media_file_id, name, age_birth,
                    target_tg_id, tags, author_id, status
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                RETURNING *;
                """,
                media_type,
                media_file_id,
                name,
                age_birth,
                target_tg_id,
                tags,
                author_id,
                status,
            )
            return dict(row)

    async def get_form(self, form_id: int) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM forms WHERE id = $1;", form_id
            )
            return dict(row) if row else None

    async def get_form_by_tg_id(self, target_tg_id: str) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM forms WHERE target_tg_id = $1 LIMIT 1;",
                str(target_tg_id).strip(),
            )
            return dict(row) if row else None
    async def get_forms(
        self,
        status: Optional[str] = None,
        author_id: Optional[int] = None,
        tag_query: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        conds, params = [], []
        if status:
            params.append(status)
            conds.append(f"status = ${len(params)}")
        if author_id:
            params.append(author_id)
            conds.append(f"author_id = ${len(params)}")
        if tag_query:
            params.append(f"%{tag_query.lower()}%")
            conds.append(f"LOWER(tags) LIKE ${len(params)}")
        where = f"WHERE {' AND '.join(conds)}" if conds else ""
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                f"SELECT * FROM forms {where} ORDER BY id DESC;", *params
            )
            return [dict(r) for r in rows]

    async def search_forms_by_text(self, query: str) -> List[Dict[str, Any]]:
        pattern = f"%{query.strip().lower()}%"
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM forms
                WHERE status = 'approved'
                  AND (LOWER(name) LIKE $1 OR LOWER(tags) LIKE $1)
                ORDER BY id DESC;
                """,
                pattern,
            )
            return [dict(r) for r in rows]

    async def update_form_field(
        self,
        form_id: int,
        field: str,
        value: str,
        media_type: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        allowed = {"name", "age_birth", "target_tg_id", "tags", "media_file_id"}
        if field not in allowed:
            return None
        async with self.pool.acquire() as conn:
            if field == "media_file_id" and media_type:
                row = await conn.fetchrow(
                    """
                    UPDATE forms
                    SET media_file_id = $1, media_type = $2, updated_at = NOW()
                    WHERE id = $3 RETURNING *;
                    """,
                    value,
                    media_type,
                    form_id,
                )
            else:
                row = await conn.fetchrow(
                    f"""
                    UPDATE forms
                    SET {field} = $1, updated_at = NOW()
                    WHERE id = $2 RETURNING *;
                    """,
                    value,
                    form_id,
                )
            return dict(row) if row else None

    async def set_form_status(
        self, form_id: int, status: str, reject_reason: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                UPDATE forms
                SET status = $1, reject_reason = $2, updated_at = NOW()
                WHERE id = $3 RETURNING *;
                """,
                status,
                reject_reason,
                form_id,
            )
            return dict(row) if row else None

    async def delete_form(self, form_id: int) -> bool:
        async with self.pool.acquire() as conn:
            res = await conn.execute("DELETE FROM forms WHERE id = $1;", form_id)
            return res == "DELETE 1"

    async def add_log(
        self,
        user_id: int,
        action_type: str,
        details: str,
        form_id: Optional[int] = None,
    ):
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO action_logs (user_id, form_id, action_type, details)
                VALUES ($1, $2, $3, $4);
                """,
                user_id,
                form_id,
                action_type,
                details,
            )

    async def get_logs(
        self, user_id: Optional[int] = None, limit: int = 20
    ) -> List[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            if user_id:
                rows = await conn.fetch(
                    "SELECT * FROM action_logs WHERE user_id = $1 ORDER BY id DESC LIMIT $2;",
                    user_id,
                    limit,
                )
            else:
                rows = await conn.fetch(
                    "SELECT * FROM action_logs ORDER BY id DESC LIMIT $1;",
                    limit,
                )
            return [dict(r) for r in rows]

    async def get_notification(self, chat_id: int) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM pending_notifications WHERE chat_id = $1;",
                chat_id,
            )
            return dict(row) if row else None

    async def upsert_notification(
        self, chat_id: int, message_id: int, count: int
    ):
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO pending_notifications (chat_id, message_id, count)
                VALUES ($1, $2, $3)
                ON CONFLICT (chat_id) DO UPDATE SET message_id = $2, count = $3;
                """,
                chat_id,
                message_id,
                count,
            )

    async def clear_notification(self, chat_id: int):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM pending_notifications WHERE chat_id = $1;", chat_id
            )

    async def get_template(self, key: str) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM templates WHERE key = $1;", key
            )
            return dict(row) if row else None

    async def update_template(self, key: str, content: str):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE templates SET content = $1 WHERE key = $2;",
                content,
                key,
            )

    async def get_protected_tags(self) -> List[str]:
        row = await self.get_template("protected_tags")
        if not row or not row["content"].strip():
            return []
        return [t.strip().lower() for t in row["content"].split(",") if t.strip()]

    async def add_protected_tag(self, tag: str) -> List[str]:
        clean = tag.strip().lower()
        if not clean.startswith("#"):
            clean = f"#{clean}"
        tags = await self.get_protected_tags()
        if clean not in tags:
            tags.append(clean)
        val = ", ".join(tags)
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO templates (key, title, content)
                VALUES ('protected_tags', 'Защищённые теги', $1)
                ON CONFLICT (key) DO UPDATE SET content = $1;
                """,
                val,
            )
        return tags

    async def remove_protected_tag(self, tag: str) -> List[str]:
        clean = tag.strip().lower()
        tags = [t for t in await self.get_protected_tags() if t != clean]
        val = ", ".join(tags)
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE templates SET content = $1 WHERE key = 'protected_tags';",
                val,
            )
        return tags

    async def export_all_data(self) -> Dict[str, List[Dict[str, Any]]]:
        async with self.pool.acquire() as conn:
            u = [dict(r) for r in await conn.fetch("SELECT * FROM users;")]
            f = [dict(r) for r in await conn.fetch("SELECT * FROM forms ORDER BY id;")]
            l = [dict(r) for r in await conn.fetch("SELECT * FROM action_logs ORDER BY id;")]
            t = [dict(r) for r in await conn.fetch("SELECT * FROM templates;")]
            return {"users": u, "forms": f, "action_logs": l, "templates": t}

        async def ensure_punishments_table(self):
        async with self.pool.acquire() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS punishments (
                    id SERIAL PRIMARY KEY,
                    target_tg_id TEXT NOT NULL,
                    punish_type TEXT NOT NULL,
                    details TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT NOW()
                );
            """)

    async def get_punishments(
        self, target_tg_id: str, limit: int = 25
    ) -> List[Dict[str, Any]]:
        await self.ensure_punishments_table()
        async with self.pool.acquire() as conn:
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

    async def count_punishments(self, target_tg_id: str) -> int:
        await self.ensure_punishments_table()
        async with self.pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT COUNT(*) FROM punishments WHERE target_tg_id = $1;",
                str(target_tg_id).strip(),
            )

    async def clear_punishments(self, target_tg_id: str):
        await self.ensure_punishments_table()
        async with self.pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM punishments WHERE target_tg_id = $1;",
                str(target_tg_id).strip(),
            )

db = Database()
