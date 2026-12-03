import os
import aiosqlite

DB_PATH = os.getenv("DB_PATH", "bot.sqlite3")


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS students (
                user_id INTEGER PRIMARY KEY,
                faculty TEXT,
                group_name TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS schedule_docs (
                faculty TEXT PRIMARY KEY,
                source_url TEXT,
                content TEXT,
                content_hash TEXT
            )
        """)
        await db.commit()


async def set_student(user_id, faculty=None, group_name=None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO students(user_id) VALUES (?)", (user_id,)
        )
        if faculty is not None:
            await db.execute(
                "UPDATE students SET faculty=? WHERE user_id=?",
                (faculty, user_id)
            )
        if group_name is not None:
            await db.execute(
                "UPDATE students SET group_name=? WHERE user_id=?",
                (group_name, user_id)
            )
        await db.commit()


async def get_student(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT user_id, faculty, group_name FROM students WHERE user_id=?",
            (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def get_subscribers(faculty):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT user_id FROM students WHERE faculty=?", (faculty,)
        ) as cursor:
            return [row[0] for row in await cursor.fetchall()]


async def get_schedule(faculty, group_name):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT content FROM schedule_docs WHERE faculty=?", (faculty,)
        ) as cursor:
            row = await cursor.fetchone()
            if not row or not row[0]:
                return None
            content = row[0]

    lines = content.splitlines()
    needle = group_name.casefold()
    matches = [i for i, line in enumerate(lines) if needle in line.casefold()]
    if not matches:
        return None

    # Return context around each matching line, avoiding an enormous full PDF dump.
    chunks = []
    for index in matches[:12]:
        start = max(0, index - 3)
        end = min(len(lines), index + 12)
        chunk = "\n".join(lines[start:end]).strip()
        if chunk and chunk not in chunks:
            chunks.append(chunk)
    return "\n\n---\n\n".join(chunks) if chunks else None
