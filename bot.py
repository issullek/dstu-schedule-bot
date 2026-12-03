import asyncio
import logging
import os

from aiohttp import web
from aiogram import Bot, Dispatcher, F, BaseMiddleware
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

from db import init_db, set_student, get_student, get_schedule
from source import refresh_all
from scheduler import start_scheduler
from faculties import FACULTIES

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("dstu_bot")

TOKEN = os.getenv("BOT_TOKEN")
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
WEBHOOK_PATH = "/telegram-webhook"
PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

if not TOKEN:
    raise RuntimeError("Не задана переменная окружения BOT_TOKEN")
if not BASE_URL.startswith("https://"):
    raise RuntimeError("RENDER_EXTERNAL_URL отсутствует или не начинается с https://")

bot = Bot(token=TOKEN)
dp = Dispatcher()


class UpdateLogMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        if isinstance(event, Message):
            log.info("Входящее сообщение user_id=%s text=%r",
                     event.from_user.id if event.from_user else None, event.text)
        elif isinstance(event, CallbackQuery):
            log.info("Нажата кнопка user_id=%s data=%r",
                     event.from_user.id, event.data)
        try:
            return await handler(event, data)
        except Exception:
            log.exception("Ошибка обработки Telegram update")
            raise


dp.update.outer_middleware(UpdateLogMiddleware())


def faculty_keyboard():
    keyboard = InlineKeyboardBuilder()
    for key, name in FACULTIES.items():
        keyboard.button(text=name, callback_data=f"faculty:{key}")
    keyboard.adjust(1)
    return keyboard.as_markup()


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "Привет! Это бот расписания ДГТУ.\n\nВыбери свой факультет:",
        reply_markup=faculty_keyboard(),
    )


@dp.callback_query(F.data.startswith("faculty:"))
async def choose_faculty(callback: CallbackQuery):
    await callback.answer()
    try:
        faculty = (callback.data or "").split(":", 1)[1]
        if faculty not in FACULTIES:
            await callback.message.answer("Неизвестный факультет. Нажми /start.")
            return
        await set_student(callback.from_user.id, faculty=faculty)
        await callback.message.answer(
            f"Выбран факультет: {FACULTIES[faculty]}\n"
            "Теперь отправь номер своей группы (например, 551)."
        )
    except Exception:
        log.exception("Не удалось сохранить факультет")
        await callback.message.answer("Не удалось сохранить факультет. Попробуй позже.")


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
            "Расписание для этой группы пока не найдено. "
            "Попробуй позже или напиши /refresh."
        )


@dp.message(Command("refresh"))
async def refresh(message: Message):
    await message.answer("Проверяю страницу расписания ДГТУ…")
    try:
        changed = await refresh_all(bot)
        await message.answer(f"Проверка завершена. Обновлённых файлов: {changed}.")
    except Exception:
        log.exception("Ручное обновление расписания завершилось ошибкой")
        await message.answer("Не удалось обновить расписание. Попробуй позже.")


@dp.message(Command("help"))
async def help_command(message: Message):
    await message.answer(
        "Команды:\n/start — выбрать факультет и группу\n"
        "/week — показать расписание\n/refresh — проверить обновления\n/help — помощь"
    )


@dp.message(F.text & ~F.text.startswith("/"))
async def save_group(message: Message):
    group_name = (message.text or "").strip()
    if not group_name or len(group_name) > 40:
        await message.answer("Отправь номер группы, например 551.")
        return
    student = await get_student(message.from_user.id)
    if not student or not student.get("faculty"):
        await message.answer("Сначала выбери факультет командой /start.")
        return
    await set_student(message.from_user.id, group_name=group_name)
    await message.answer(
        f"Группа {group_name} сохранена.\nНапиши /week, чтобы посмотреть расписание."
    )


@web.middleware
async def request_log_middleware(request, handler):
    if request.path == WEBHOOK_PATH:
        log.info("HTTP webhook request: %s %s", request.method, request.path)
    response = await handler(request)
    return response


async def initial_refresh():
    try:
        changed = await refresh_all(bot)
        log.info("Начальное обновление расписания завершено, изменено: %s", changed)
    except Exception:
        log.exception("Начальное обновление расписания не удалось")


async def on_startup(app: web.Application):
    await init_db()
    start_scheduler(bot)

    webhook_url = BASE_URL + WEBHOOK_PATH
    kwargs = {
        "url": webhook_url,
        "drop_pending_updates": True,
        "allowed_updates": dp.resolve_used_update_types(),
    }
    if WEBHOOK_SECRET:
        kwargs["secret_token"] = WEBHOOK_SECRET

    await bot.set_webhook(**kwargs)
    info = await bot.get_webhook_info()
    log.info(
        "WEBHOOK_READY url=%s pending=%s last_error=%s",
        info.url, info.pending_update_count, info.last_error_message,
    )
    app["initial_refresh_task"] = asyncio.create_task(initial_refresh())


async def on_shutdown(app: web.Application):
    task = app.get("initial_refresh_task")
    if task and not task.done():
        task.cancel()
    try:
        await bot.delete_webhook()
    finally:
        await bot.session.close()


async def health(request: web.Request):
    return web.json_response({"status": "ok", "webhook": WEBHOOK_PATH})


def create_app():
    app = web.Application(middlewares=[request_log_middleware])
    app.router.add_get("/", health)
    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=WEBHOOK_SECRET,
    ).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)
    return app


if __name__ == "__main__":
    log.info("Starting webhook server on 0.0.0.0:%s", PORT)
    web.run_app(create_app(), host="0.0.0.0", port=PORT)
