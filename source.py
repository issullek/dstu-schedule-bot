import hashlib
import logging
import re
from io import BytesIO

import aiohttp
import fitz
import pytesseract
from PIL import Image

from db import save_schedule

log = logging.getLogger(__name__)

# Official faculty timetable PDF supplied by the user.
FRIBS_PDF_URL = (
    "https://back.dstu.ru/documents/"
    "raspisanie_fribs_dsturu_9fabb5a60a9522369a7611db7112aa23.pdf"
)
GROUP_RE = re.compile(r"(?<![А-ЯA-Z0-9])([РP]\s?\d{3})(?!\d)", re.IGNORECASE)


def _ocr_page(page):
    # Render the whole page, not one hard-coded group column.
    pix = page.get_pixmap(matrix=fitz.Matrix(2.4, 2.4), alpha=False)
    image = Image.open(BytesIO(pix.tobytes("png"))).convert("RGB")
    return pytesseract.image_to_string(
        image, lang="rus+eng", config="--oem 1 --psm 11"
    )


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
            text = _ocr_page(page)
            found = {m.group(1).upper().replace(" ", "") for m in GROUP_RE.finditer(text)}
            groups.update(found)
            pages.append(
                f"===== СТРАНИЦА {page_no} =====\n"
                f"Группы, распознанные на странице: {', '.join(sorted(found)) or 'не определены'}\n"
                f"{text.strip()}"
            )
            log.info("OCR page=%s detected_groups=%s chars=%s",
                     page_no, sorted(found), len(text))
        document.close()

        full_text = (
            "ОФИЦИАЛЬНОЕ РАСПИСАНИЕ ФРиБС ДГТУ\n"
            "Распознано OCR со всех страниц PDF. Проверяйте спорные символы по оригиналу.\n"
            f"Источник: {FRIBS_PDF_URL}\n"
            f"Обнаруженные обозначения групп: {', '.join(sorted(groups)) or 'не распознаны'}\n\n"
            + "\n\n".join(pages)
        )
        if not any(p.strip() for p in pages):
            log.warning("OCR не вернул текст ни с одной страницы")
            return 0

        await save_schedule("radio", FRIBS_PDF_URL, full_text, digest)
        log.info("Полный OCR ФРиБС завершён: pages=%d groups=%s",
                 len(pages), sorted(groups))
        return 1
    except Exception:
        log.exception("Ошибка загрузки/OCR расписания ФРиБС")
        return 0


def extract_groups(text):
    return sorted({m.group(1).upper().replace(" ", "") for m in GROUP_RE.finditer(text)})
