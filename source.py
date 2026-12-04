import hashlib
import logging
import aiohttp
from bs4 import BeautifulSoup
from faculties import FACULTIES
from db import save_schedule

log = logging.getLogger(__name__)
SCHEDULE_URL = "https://dstu.ru/raspisanie"

async def refresh_all(bot=None):
    """Fetch the public schedule page. PDF parsing is intentionally conservative."""
    changed = 0
    timeout = aiohttp.ClientTimeout(total=25)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(SCHEDULE_URL) as response:
                response.raise_for_status()
                html = await response.text()
    except Exception:
        log.exception("Не удалось загрузить страницу расписания %s", SCHEDULE_URL)
        return 0

    soup = BeautifulSoup(html, "html.parser")
    links = [(a.get_text(" ", strip=True), a.get("href", "")) for a in soup.find_all("a", href=True)]
    pdfs = [(label, href) for label, href in links if ".pdf" in href.lower()]
    for key, faculty_name in FACULTIES.items():
        match = next(((label, href) for label, href in pdfs
                      if key in (label + " " + href).lower()
                      or any(word.lower() in (label + " " + href).lower()
                             for word in faculty_name.split() if len(word) > 5)), None)
        if not match:
            log.warning("PDF для факультета %s не найден на странице %s", key, SCHEDULE_URL)
            continue
        label, href = match
        if href.startswith("/"):
            href = "https://dstu.ru" + href
        elif href.startswith("//"):
            href = "https:" + href
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(href) as response:
                    response.raise_for_status()
                    pdf_bytes = await response.read()
            # Keep source URL and checksum even when text extraction is unavailable.
            digest = hashlib.sha256(pdf_bytes).hexdigest()
            try:
                import io, pdfplumber
                with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
                    text = "\n".join(page.extract_text() or "" for page in pdf.pages).strip()
            except Exception:
                log.exception("Не удалось прочитать PDF факультета %s", key)
                continue
            if not text:
                log.warning("В PDF факультета %s не извлечён текст; возможно, документ — скан", key)
                continue
            await save_schedule(key, href, text, digest)
            changed += 1
        except Exception:
            log.exception("Ошибка загрузки/разбора PDF факультета %s", key)
    return changed
