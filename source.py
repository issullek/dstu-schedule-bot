import hashlib
import logging
import re

import aiohttp
import fitz

from db import save_schedule

log = logging.getLogger(__name__)

FRIBS_PDF_URL = (
    "https://back.dstu.ru/documents/"
    "raspisanie_fribs_dsturu_9fabb5a60a9522369a7611db7112aa23.pdf"
)
GROUP_RE = re.compile(r"(?<![А-ЯA-Z0-9])([РP]\s?\d{3})(?!\d)", re.IGNORECASE)


def _extract_page_text(page):
    return page.get_text("text")


async def refresh_all(bot=None):
    timeout = aiohttp.ClientTimeout(total=90)
    headers = {"User-Agent": "Mozilla/5.0 (compatible; DSTUScheduleBot/1.0)"}
    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            async with session.get(FRIBS_PDF_URL) as response:
                response.raise_for_status()
                pdf_bytes = await response.read()

        digest = hashlib.sha256(pdf_bytes).hexdigest()
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
        pages = []
        groups = set()

        for page_no, page in enumerate(document, start=1):
            text = _extract_page_text(page)
            found = {m.group(1).upper().replace(" ", "") for m in GROUP_RE.finditer(text)}
            groups.update(found)
            pages.append(
                f"===== СТРАНИЦА {page_no} =====\n"
                f"Группы на странице: {', '.join(sorted(found)) or 'не определены'}\n"
                f"{text.strip()}"
            )
            log.info("PDF page=%s detected_groups=%s chars=%s",
                     page_no, sorted(found), len(text))
        document.close()

        full_text = (
            "ОФИЦИАЛЬНОЕ РАСПИСАНИЕ ФРиБС ДГТУ\n"
            f"Источник: {FRIBS_PDF_URL}\n"
            f"Обнаруженные обозначения групп: {', '.join(sorted(groups)) or 'не распознаны'}\n\n"
            + "\n\n".join(pages)
        )
        if not any(p.strip() for p in pages):
            log.warning("В PDF не найден текстовый слой")
            return 0

        await save_schedule("radio", FRIBS_PDF_URL, full_text, digest)
        log.info("Чтение PDF ФРиБС завершено: pages=%d groups=%s",
                 len(pages), sorted(groups))
        return 1
    except Exception:
        log.exception("Ошибка загрузки/чтения расписания ФРиБС")
        return 0


def extract_groups(text):
    return sorted({m.group(1).upper().replace(" ", "") for m in GROUP_RE.finditer(text)})
