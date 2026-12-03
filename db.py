import aiosqlite

DB = "bot.sqlite3"

async def init_db():
    async with aiosqlite.connect(DB) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS students(
            user_id INTEGER PRIMARY KEY, faculty TEXT, group_name TEXT, notify INTEGER DEFAULT 1)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS documents(
            faculty TEXT PRIMARY KEY, url TEXT, sha256 TEXT, extracted_text TEXT, checked_at TEXT)""")
        await db.commit()

async def set_student(user_id, faculty=None, group=None):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR IGNORE INTO students(user_id) VALUES(?)", (user_id,))
        if faculty is not None:
            await db.execute("UPDATE students SET faculty=? WHERE user_id=?", (faculty, user_id))
        if group is not None:
            await db.execute("UPDATE students SET group_name=? WHERE user_id=?", (group, user_id))
        await db.commit()

async def get_student(user_id):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT faculty, group_name FROM students WHERE user_id=?", (user_id,))
        row = await cur.fetchone()
        return {"faculty": row[0], "group": row[1]} if row else None

async def get_schedule(faculty, group):
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("SELECT extracted_text FROM documents WHERE faculty=?", (faculty,))
        row = await cur.fetchone()
    if not row or not row[0]:
        return None
    return find_group_block(row[0], group)

def find_group_block(text, group):
    # Базовый поиск фрагмента по названию группы. Требует адаптации под реальную верстку PDF.
    lines = text.splitlines()
    hits = [i for i, line in enumerate(lines) if group.casefold() in line.casefold()]
    if not hits:
        return None
    chunks = []
    for i in hits[:4]:
        chunks.append("\\n".join(lines[max(0, i-2):min(len(lines), i+35)]))
    return "РАСПИСАНИЕ: " + group + "\\n\\n" + "\\n\\n---\\n\\n".join(chunks)
