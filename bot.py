import asyncio
import logging
import os

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from dotenv import load_dotenv

from db import init_db, set_student, get_student, get_schedule
from source import refresh_all
from scheduler import start_scheduler
from faculties import FACULTIES

load_dotenv()
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("dstu_bot")

TOKEN = os.getenv("BOT_TOKEN", "").strip()
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_PATH = "/telegram-webhook"

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в Render → Environment")
if not BASE_URL:
    raise RuntimeError("Не задан RENDER_EXTERNAL_URL. Проверь тип Render Web Service.")

bot = Bot(token=TOKEN)
dp = Dispatcher()

def faculty_kb():
    kb = InlineKeyboardBuilder()
    for key, name in FACULTIES.items():
        kb.button(text=name, callback_data=f"fac:{key}")
    kb.adjust(1)
    return kb.as_markup()

@dp.message(CommandStart())
async def start(message: Message):
    await message.answer("Привет! Это бот расписания ДГТУ.\nВыбери факультет:", reply_markup=faculty_kb())

@dp.callback_query(F.data.startswith("fac:"))
async def choose_faculty(callback: CallbackQuery):
    key = callback.data.split(":", 1)[1]
    if key not in FACULTIES:
        await callback.answer("Неизвестный факультет", show_alert=True)
        return
    await set_student(callback.from_user.id, faculty=key)
    await callback.answer()
    await callback.message.answer(f"Выбран факультет: {FACULTIES[key]}\nТеперь отправь номер группы.")

@dp.message(F.text, ~F.text.startswith("/"))
async def save_group(message: Message):
    group = message.text.strip()
    student = await get_student(message.from_user.id)
    if not student or not student.get("faculty"):
        await message.answer("Сначала выбери факультет: /start")
        return
    if not group or len(group) > 40:
        await message.answer("Отправь номер группы (до 40 символов).")
        return
    await set_student(message.from_user.id, group=group)
    await message.answer(f"Группа {group} сохранена. Команда /week покажет доступное расписание.")

@dp.message(Command("week"))
async def week(message: Message):
    student = await get_student(message.from_user.id)
    if not student or not student.get("faculty") or not student.get("group_name"):
        await message.answer("Сначала настрой профиль: /start")
        return
    data = await get_schedule(student["faculty"], student["group_name"])
    await message.answer(data[:3900] if data else "Расписание пока не удалось распознать. Парсер PDF требует настройки.")

@dp.message(Command("refresh"))
async def refresh(message: Message):
    await message.answer("Проверяю страницу расписания…")
    count = await refresh_all(bot)
    await message.answer(f"Проверка завершена. Обработано PDF: {count}.")

@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer("/start — выбрать факультет и группу\n/week — расписание\n/refresh — обновить данные")

@web.middleware
async def log_webhook(request, handler):
    if request.path == WEBHOOK_PATH:
        log.info("WEBHOOK_REQUEST method=%s path=%s", request.method, request.path)
    return await handler(request)

async def main():
    await init_db()
    app = web.Application(middlewares=[log_webhook])
    SimpleRequestHandler(dispatcher=dp, bot=bot).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    log.info("HTTP_SERVER_READY port=%s", PORT)

    try:
        await bot.set_webhook(
            f"{BASE_URL}{WEBHOOK_PATH}",
            allowed_updates=dp.resolve_used_update_types(),
            drop_pending_updates=False,
        )
        info = await bot.get_webhook_info()
        log.info("WEBHOOK_VERIFY actual=%r expected=%r pending=%s last_error=%r",
                 info.url, f"{BASE_URL}{WEBHOOK_PATH}",
                 info.pending_update_count, info.last_error_message)
        if info.url != f"{BASE_URL}{WEBHOOK_PATH}":
            raise RuntimeError("Telegram не подтвердил адрес webhook; смотри WEBHOOK_VERIFY в логах")
        start_scheduler(bot)
        try:
            count = await refresh_all(bot)
            log.info("Начальное обновление расписания завершено, обработано PDF: %s", count)
        except Exception:
            log.exception("Начальное обновление расписания завершилось ошибкой")
        log.info("WEBHOOK_SERVER_READY")
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
