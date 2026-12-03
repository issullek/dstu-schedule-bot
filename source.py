import hashlib, os, tempfile, logging
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse
import aiohttp, aiosqlite
from bs4 import BeautifulSoup
import pdfplumber
from db import DB
from faculties import FACULTIES

PAGE = "https://dstu.ru/raspisanie"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; DGTUScheduleBot/1.0)"}

def faculty_match(key, label, href, link_text):
    s = (label + " " + href + " " + link_text).lower()
    aliases = {
        "fribs": ["фрибс", "радиоэлектроники", "биотехнических"],
        "fktie": ["фктиэ", "компьютерных технологий"],
        "fis": ["фис", "информационных систем"],
        "fngp": ["фнгип", "нефти", "газоп"],
        "asf": ["асф", "архитектурно"],
        "tf": ["расписание тф", "технологический факультет"],
        "fspo": ["фспо", "среднего профессионального"],
        "zaoch": ["заочный факультет"],
    }
    return any(x in s for x in aliases.get(key, [label.lower()]))

async def download_pdf(session, url):
    async with session.get(url, headers=HEADERS, timeout=60) as r:
        r.raise_for_status()
        return await r.read()

def extract_pdf_text(path):
    pages = []
    with pdfplumber.open(path) as pdf:
        for n, page in enumerate(pdf.pages, 1):
            pages.append(f"\\n=== Страница {n} ===\\n" + (page.extract_text(layout=True) or page.extract_text() or ""))
    return "\\n".join(pages).strip()

async def refresh_all(bot=None):
    changed = 0
    timeout = aiohttp.ClientTimeout(total=90)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(PAGE, headers=HEADERS) as r:
            r.raise_for_status()
            html = await r.text()
        soup = BeautifulSoup(html, "html.parser")
        links = []
        for a in soup.find_all("a", href=True):
            href = urljoin(PAGE, a["href"])
            label = a.get_text(" ", strip=True)
            if urlparse(href).path.lower().endswith(".pdf"):
                links.append((href, label))
        for key, faculty_name in FACULTIES.items():
            candidates = [(u, t) for u, t in links if faculty_match(key, faculty_name, u, t)]
            if not candidates:
                logging.warning("PDF link not found for %s", key)
                continue
            url, label = candidates[0]
            try:
                content = await download_pdf(session, url)
                digest = hashlib.sha256(content).hexdigest()
                async with aiosqlite.connect(DB) as db:
                    cur = await db.execute("SELECT sha256 FROM documents WHERE faculty=?", (key,))
                    old = await cur.fetchone()
                if old and old[0] == digest:
                    continue
                with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
                    f.write(content); path = f.name
                try:
                    text = extract_pdf_text(path)
                finally:
                    os.unlink(path)
                async with aiosqlite.connect(DB) as db:
                    await db.execute("""INSERT INTO documents(faculty,url,sha256,extracted_text,checked_at)
                        VALUES(?,?,?,?,?) ON CONFLICT(faculty) DO UPDATE SET
                        url=excluded.url, sha256=excluded.sha256,
                        extracted_text=excluded.extracted_text, checked_at=excluded.checked_at""",
                        (key, url, digest, text, datetime.now(timezone.utc).isoformat()))
                    await db.commit()
                changed += 1
                if old and bot:
                    async with aiosqlite.connect(DB) as db:
                        cur = await db.execute("SELECT user_id FROM students WHERE faculty=? AND notify=1", (key,))
                        users = await cur.fetchall()
                    for (uid,) in users:
                        try:
                            await bot.send_message(uid, f"⚠️ На сайте ДГТУ обнаружен новый файл расписания для факультета «{faculty_name}». Проверь /week.")
                        except Exception:
                            pass
            except Exception:
                logging.exception("Failed to refresh %s", key)
    return changed
