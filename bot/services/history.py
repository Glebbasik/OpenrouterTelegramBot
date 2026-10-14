from pathlib import Path

import aiosqlite


class HistoryStore:
    """История диалогов в SQLite через aiosqlite."""

    def __init__(self, db_path: str) -> None:
        self._db_path = Path(db_path)
        self._db: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self._db_path)
        await self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id    INTEGER NOT NULL,
                role       TEXT    NOT NULL,
                content    TEXT    NOT NULL,
                created_at TEXT    NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        await self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_chat_id ON messages (chat_id, id)"
        )
        await self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    async def add(self, chat_id: int, role: str, content: str) -> int:
        cur = await self._db.execute(
            "INSERT INTO messages (chat_id, role, content) VALUES (?, ?, ?)",
            (chat_id, role, content),
        )
        await self._db.commit()
        return cur.lastrowid

    async def get_by_id(self, chat_id: int, msg_id: int) -> str | None:
        async with self._db.execute(
            "SELECT content FROM messages WHERE id = ? AND chat_id = ?", (msg_id, chat_id)
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row else None

    async def get_recent(self, chat_id: int, limit: int) -> list[dict[str, str]]:
        """Последние limit сообщений чата в хронологическом порядке."""
        async with self._db.execute(
            "SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
            (chat_id, limit),
        ) as cursor:
            rows = await cursor.fetchall()
        return [{"role": role, "content": content} for role, content in reversed(rows)]

    async def clear(self, chat_id: int) -> None:
        await self._db.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
        await self._db.commit()

    async def get_setting(self, key: str) -> str | None:
        async with self._db.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ) as cursor:
            row = await cursor.fetchone()
        return row[0] if row else None

    async def set_setting(self, key: str, value: str) -> None:
        await self._db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await self._db.commit()

    def _user_key(self, user_id: int) -> str:
        return f"user_model:{user_id}"

    async def get_user_model(self, user_id: int) -> str | None:
        """Модель, назначенная админом конкретному пользователю, или None."""
        return await self.get_setting(self._user_key(user_id))

    async def set_user_model(self, user_id: int, model: str) -> None:
        await self.set_setting(self._user_key(user_id), model)

    async def clear_user_model(self, user_id: int) -> None:
        await self._db.execute(
            "DELETE FROM settings WHERE key = ?", (self._user_key(user_id),)
        )
        await self._db.commit()

    async def list_chats(self) -> list[tuple[int, int, str]]:
        """(chat_id, число сообщений, последняя активность) для всех, кто писал боту."""
        async with self._db.execute(
            "SELECT chat_id, COUNT(*), MAX(created_at) FROM messages "
            "GROUP BY chat_id ORDER BY MAX(id) DESC"
        ) as cursor:
            rows = await cursor.fetchall()
        return [(int(c), int(n), ts) for c, n, ts in rows]

    async def list_user_models(self) -> dict[int, str]:
        """Все назначенные админом модели: {user_id: model}."""
        async with self._db.execute(
            "SELECT key, value FROM settings WHERE key LIKE 'user_model:%' ORDER BY key"
        ) as cursor:
            rows = await cursor.fetchall()
        return {int(key.rsplit(":", 1)[1]): value for key, value in rows if value}
