import logging
import os
import re
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from db import get_schedule, get_student, init_db, set_student
from faculties import FACULTIES
from schedule_data import READY_SCHEDULES
from scheduler import start_scheduler
from source import refresh_all

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dstu_bot")

BOT_TOKEN = os.environ["BOT_TOKEN"]
PORT = int(os.environ.get("PORT", "10000"))
WEBHOOK_BASE_URL = os.environ.get("RENDER_EXTERNAL_URL") or os.environ.get("WEBHOOK_URL", "")
WEBHOOK_PATH = "/telegram-webhook"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


def _normalize_group(raw: str) -> str:
    return raw.strip().upper().replace("P", "Р").replace(" ", "")


def faculties_kb():
    kb = InlineKeyboardBuilder()
    for fac_key, fac_title in FACULTIES.items():
        kb.button(text=fac_title, callback_data=f"fac:{fac_key}")
    kb.adjust(1)
    return kb.as_markup()


def week_kb(group: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="1–3 неделя", callback_data=f"wk:{group}:1-3")
    kb.button(text="2–4 неделя", callback_data=f"wk:{group}:2-4")
    kb.adjust(2)
    return kb.as_markup()


@dp.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        "Привет! Выбери факультет ДГТУ:",
        reply_markup=faculties_kb(),
    )


@dp.callback_query(F.data.startswith("fac:"))
async def choose_faculty(callback: CallbackQuery):
    fac_key = callback.data.split(":", 1)[1]
    fac_title = FACULTIES.get(fac_key, fac_key)
    await set_student(callback.from_user.id, faculty=fac_key)
    await callback.answer()
    await callback.message.answer(
        f"Выбран факультет: {fac_title}\n"
        "Теперь отправь обозначение группы, например Р551."
    )


@dp.message(Command("groups"))
async def cmd_groups(message: Message):
    student = await get_student(message.from_user.id)
    if not student or not student.get("faculty"):
        await message.answer("Сначала выбери факультет через /start")
        return
    data = await get_schedule(student["faculty"], "")
    if not data:
        await message.answer("Группы, распознанные в PDF:\nПока не распознаны")
        return
    found = sorted(set(re.findall(r"\b[А-ЯA-Z]{1,3}\d{2,4}\b", data)))
    if not found:
        await message.answer("Группы, распознанные в PDF:\nПока не распознаны")
        return
    await message.answer("Группы, распознанные в PDF:\n" + ", ".join(found))


@dp.message(Command("refresh"))
async def cmd_refresh(message: Message):
    student = await get_student(message.from_user.id)
    if not student or not student.get("faculty"):
        await message.answer("Сначала выбери факультет через /start")
        return
    await message.answer("Запускаю обновление и обработку PDF. Это может занять время...")
    ok = await refresh_all(bot)
    if ok:
        await message.answer("Обновление завершено. Расписание обновлено.")
    else:
        await message.answer("Не удалось обновить расписание из PDF. Попробуй позже или используй /week для готового расписания.")


@dp.message(Command("week"))
async def week(message: Message):
    student = await get_student(message.from_user.id)
    if not student or not student.get("faculty") or not student.get("group_name"):
        await message.answer("Сначала настрой профиль: /start")
        return

    group = _normalize_group(student["group_name"])
    if group in READY_SCHEDULES:
        await message.answer(
            READY_SCHEDULES[group]["1-3"],
            parse_mode="HTML",
            reply_markup=week_kb(group),
        )
        return

    data = await get_schedule(student["faculty"], group)
    if not data:
        await message.answer(
            f"Готового расписания для группы {group} пока нет в базе, а PDF — скан без текстового слоя. "
            "Пришли скриншоты/PDF этой группы, и я помогу добавить её в бота."
        )
        return

    sections = re.split(r"(?=^===== СТРАНИЦА \d+ =====)", data, flags=re.MULTILINE)
    matches = [s for s in sections if re.search(rf"(?<![А-ЯA-Z0-9]){re.escape(group)}(?!\d)", s, re.I)]
    if not matches:
        await message.answer(
            f"Для группы {group} расписание в скане PDF не распозналось."
        )
        return
    result = f"Найдено страниц для группы {group}:\n\n" + "\n\n".join(matches)
    for start in range(0, len(result), 3900):
        await message.answer(result[start:start + 3900])


@dp.callback_query(F.data.startswith("wk:"))
async def choose_week(callback: CallbackQuery):
    _, group, period = callback.data.split(":", 2)
    text = READY_SCHEDULES.get(group, {}).get(period)
    if not text:
        try:
            await callback.answer("Расписание на этот период не найдено", show_alert=True)
        except TelegramBadRequest:
            pass
        return

    try:
        await callback.answer()
    except TelegramBadRequest:
        pass

    try:
        await callback.message.edit_text(
            text,
            parse_mode="HTML",
            reply_markup=week_kb(group),
        )
    except TelegramBadRequest:
        pass


@dp.message(F.text & ~F.text.startswith("/"))
async def save_group_text(message: Message):
    group_raw = _normalize_group(message.text)
    if not re.fullmatch(r"[А-ЯA-Z]{1,4}\d{2,4}", group_raw):
        await message.answer("Отправь обозначение группы, например Р551.")
        return
    student = await get_student(message.from_user.id)
    faculty = student.get("faculty") if student else None
    await set_student(message.from_user.id, faculty=faculty, group=group_raw)
    await message.answer(
        f"Группа {group_raw} сохранена. Команда /week покажет расписание."
    )


async def handle_health(request: web.Request) -> web.Response:
    return web.Response(text="OK")


async def handle_webhook(request: web.Request) -> web.Response:
    logger.info("WEBHOOK_REQUEST method=%s path=%s", request.method, request.path)
    update = await request.json()
    await dp.feed_webhook_update(bot, update)
    return web.Response(text="OK")


async def on_startup(app: web.Application):
    await init_db()
    if WEBHOOK_BASE_URL:
        webhook_url = f"{WEBHOOK_BASE_URL.rstrip('/')}{WEBHOOK_PATH}"
        await bot.set_webhook(webhook_url)
        info = await bot.get_webhook_info()
        logger.info(
            "WEBHOOK_VERIFY actual='%s' expected='%s' pending=%s last_error=%s",
            info.url,
            webhook_url,
            info.pending_update_count,
            info.last_error_message,
        )
    start_scheduler(bot)


async def on_cleanup(app: web.Application):
    await bot.session.close()


def main():
    app = web.Application()
    app.router.add_get("/", handle_health)
    app.router.add_post(WEBHOOK_PATH, handle_webhook)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    web.run_app(app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
