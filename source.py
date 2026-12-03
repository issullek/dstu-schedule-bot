import hashlib
import io
import logging
from urllib.parse import urljoin

import aiohttp
import aiosqlite
import pdfplumber
from bs4 import BeautifulSoup

from db import DB_PATH, get_subscribers
from faculties import FACULTIES

SCHEDULE_URL = "https://dstu.ru/raspisanie"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; DGTUScheduleBot/1.0)"}


def normalize(value):
    return " ".join((value or "").lower().replace("ё", "е").split())


async def fetch_text(session, url):
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=40)) as response:
        response.raise_for_status()
        return await response.text()


async def extract_pdf(session, url):
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=90)) as response:
        response.raise_for_status()
        data = await response.read()
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


async def save_doc(faculty, url, content):
    digest = hashlib.sha256(content.encode("utf-8", errors="ignore")).hexdigest()
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT content_hash FROM schedule_docs WHERE faculty=?", (faculty,)
        ) as cursor:
            old = await cursor.fetchone()
        changed = not old or old[0] != digest
        await db.execute(
            """
            INSERT INTO schedule_docs(faculty, source_url, content, content_hash)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(faculty) DO UPDATE SET
                source_url=excluded.source_url,
                content=excluded.content,
                content_hash=excluded.content_hash
            """,
            (faculty, url, content, digest),
        )
        await db.commit()
    return changed


async def refresh_all(bot=None):
    changed_count = 0
    timeout = aiohttp.ClientTimeout(total=120)
    async with aiohttp.ClientSession(headers=HEADERS, timeout=timeout) as session:
        html = await fetch_text(session, SCHEDULE_URL)
        soup = BeautifulSoup(html, "html.parser")
        links = []
        for anchor in soup.find_all("a", href=True):
            href = anchor["href"].strip()
            if ".pdf" in href.lower():
                links.append((urljoin(SCHEDULE_URL, href), anchor.get_text(" ", strip=True)))

        if not links:
            logging.warning("На странице расписания не найдены PDF-ссылки")
            return 0

        for key, faculty_name in FACULTIES.items():
            terms = [normalize(faculty_name)]
            if key == "radio":
                terms.extend(["радиоэлектроники", "биотехнических"])
            selected = None
            for url, label in links:
                haystack = normalize(label + " " + url)
                if any(term and term in haystack for term in terms):
                    selected = url
                    break
            if not selected:
                logging.warning("PDF для факультета %s не найден", key)
                continue

            try:
                content = await extract_pdf(session, selected)
                if not content.strip():
                    logging.warning("В PDF факультета %s не извлечён текст", key)
                    continue
                changed = await save_doc(key, selected, content)
                if changed:
                    changed_count += 1
                    if bot:
                        for user_id in await get_subscribers(key):
                            try:
                                await bot.send_message(
                                    user_id,
                                    "Похоже, расписание факультета обновилось. "
                                    "Посмотри актуальную версию командой /week.",
                                )
                            except Exception:
                                logging.exception("Не удалось уведомить user_id=%s", user_id)
            except Exception:
                logging.exception("Не удалось обработать PDF факультета %s: %s", key, selected)

    return changed_count
