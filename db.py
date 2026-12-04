import aiosqlite
from pathlib import Path

DB_PATH = Path("data") / "bot.sqlite3"

async def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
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

async def set_student(user_id, faculty=None, group=None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO students(user_id) VALUES (?)", (user_id,)
        )
        if faculty is not None:
            await db.execute("UPDATE students SET faculty=? WHERE user_id=?", (faculty, user_id))
        if group is not None:
            await db.execute("UPDATE students SET group_name=? WHERE user_id=?", (group, user_id))
        await db.commit()

async def get_student(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM students WHERE user_id=?", (user_id,))
        row = await cur.fetchone()
        return dict(row) if row else None

async def get_subscribers(faculty):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT user_id FROM students WHERE faculty=?", (faculty,))
        return [row[0] for row in await cur.fetchall()]

async def get_schedule(faculty, group=None):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT content FROM schedule_docs WHERE faculty=?", (faculty,))
        row = await cur.fetchone()
        return row[0] if row and row[0] else None

async def save_schedule(faculty, source_url, content, content_hash):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO schedule_docs(faculty, source_url, content, content_hash)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(faculty) DO UPDATE SET
              source_url=excluded.source_url,
              content=excluded.content,
              content_hash=excluded.content_hash
        """, (faculty, source_url, content, content_hash))
        await db.commit()
