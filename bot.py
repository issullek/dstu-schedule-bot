import asyncio
import logging
import os

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

from db import init_db, set_student, get_student, get_schedule
from source import refresh_all
from scheduler import start_scheduler
from faculties import FACULTIES

TOKEN = os.getenv("BOT_TOKEN")
BASE_URL = os.getenv("RENDER_EXTERNAL_URL")
WEBHOOK_PATH = "/telegram-webhook"

if not TOKEN:
    raise RuntimeError("Не задана переменная окружения BOT_TOKEN")
if not BASE_URL:
    raise RuntimeError("Render не передал RENDER_EXTERNAL_URL. Проверь тип сервиса: Web Service.")

bot = Bot(token=TOKEN)
dp = Dispatcher()


def faculty_keyboard():
    keyboard = InlineKeyboardBuilder()
    for key, name in FACULTIES.items():
        keyboard.button(text=name, callback_data=f"faculty:{key}")
    keyboard.adjust(1)
    return keyboard.as_markup()


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "Привет! Это бот расписания ДГТУ.\n\n"
        "Выбери свой факультет:",
        reply_markup=faculty_keyboard()
    )



@dp.callback_query(F.data.startswith("faculty:"))
async def choose_faculty(callback: CallbackQuery):
    # Сразу убираем индикатор загрузки в Telegram
    await callback.answer()

    try:
        faculty = callback.data.split(":", 1)[1]

        if faculty not in FACULTIES:
            await callback.message.answer("Неизвестный факультет. Нажми /start.")
            return

        await set_student(callback.from_user.id, faculty=faculty)

        await callback.message.answer(
            f"Выбран факультет: {FACULTIES[faculty]}\n"
            "Теперь отправь номер своей группы (например, 551)."
        )

    except Exception:
        logging.exception("Ошибка при выборе факультета")
        await callback.message.answer(
            "Не удалось сохранить факультет. Попробуй ещё раз позже."
        )



@dp.message(Command("week"))
async def week(message: Message):
    student = await get_student(message.from_user.id)
    if not student or not student.get("faculty") or not student.get("group_name"):
        await message.answer("Сначала настрой профиль: /start")
        return
    schedule = await get_schedule(student["faculty"], student["group_name"])
    if schedule:
        await message.answer(schedule[:3900])
    else:
        await message.answer(
            "Пока не удалось найти расписание для этой группы.\n"
            "Попробуй позже команду /refresh."
        )


@dp.message(Command("refresh"))
async def refresh(message: Message):
    await message.answer("Проверяю страницу расписания ДГТУ…")
    try:
        changed = await refresh_all(bot)
        await message.answer(f"Проверка завершена. Обновлённых файлов: {changed}.")
    except Exception:
        logging.exception("Manual refresh failed")
        await message.answer("Не удалось обновить расписание. Попробуй позже.")


@dp.message(Command("help"))
async def help_command(message: Message):
    await message.answer(
        "Команды:\n"
        "/start — выбрать факультет и группу\n"
        "/week — показать расписание\n"
        "/refresh — проверить обновления\n"
        "/help — помощь"
    )


@dp.message(F.text)
async def save_group(message: Message):
    group_name = (message.text or "").strip()
    if not group_name or len(group_name) > 40:
        await message.answer("Отправь короткий номер группы, например 551.")
        return
    student = await get_student(message.from_user.id)
    if not student or not student.get("faculty"):
        await message.answer("Сначала выбери факультет командой /start.")
        return
    await set_student(message.from_user.id, group_name=group_name)
    await message.answer(
        f"Группа {group_name} сохранена.\n"
        "Напиши /week, чтобы посмотреть расписание."
    )


async def on_startup(app: web.Application):
    await init_db()
    try:
        await refresh_all(bot)
    except Exception:
        logging.exception("Initial schedule refresh failed")
    start_scheduler(bot)
    webhook_url = BASE_URL.rstrip("/") + WEBHOOK_PATH
    await bot.set_webhook(webhook_url, drop_pending_updates=True)
    logging.info("Webhook configured: %s", webhook_url)


async def on_shutdown(app: web.Application):
    await bot.delete_webhook()
    await bot.session.close()


async def health(request: web.Request):
    return web.Response(text="DGTU schedule bot is running")


def create_app():
    app = web.Application()
    app.router.add_get("/", health)
    SimpleRequestHandler(dispatcher=dp, bot=bot).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    web.run_app(
        create_app(),
        host="0.0.0.0",
        port=int(os.getenv("PORT", "10000"))
    )
