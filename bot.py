import asyncio, logging, os
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from dotenv import load_dotenv
from db import init_db, set_student, get_student, get_schedule
from source import refresh_all
from scheduler import start_scheduler
from faculties import FACULTIES

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("Укажите BOT_TOKEN в .env")

bot = Bot(TOKEN)
dp = Dispatcher()

def faculty_kb():
    b = InlineKeyboardBuilder()
    for key, name in FACULTIES.items():
        b.button(text=name, callback_data=f"fac:{key}")
    b.adjust(1)
    return b.as_markup()

@dp.message(CommandStart())
async def start(m: Message):
    await m.answer(
        "Привет! Это бот расписания ДГТУ.\\n"
        "Выбери факультет, затем укажи номер группы.",
        reply_markup=faculty_kb()
    )

@dp.callback_query(F.data.startswith("fac:"))
async def choose_faculty(c: CallbackQuery):
    key = c.data.split(":", 1)[1]
    await set_student(c.from_user.id, faculty=key)
    await c.message.answer(f"Факультет выбран: {FACULTIES[key]}\\nТеперь отправь номер группы сообщением.")
    await c.answer()

@dp.message(F.text, ~F.text.startswith("/"))
async def save_group(m: Message):
    group = m.text.strip()
    if len(group) > 40 or not group:
        await m.answer("Отправь короткий номер или название группы.")
        return
    student = await get_student(m.from_user.id)
    if not student or not student.get("faculty"):
        await m.answer("Сначала выбери факультет командой /start.")
        return
    await set_student(m.from_user.id, group=group)
    await m.answer(f"Группа {group} сохранена.\\nКоманды: /week — расписание, /refresh — проверить сайт.")

@dp.message(Command("week"))
async def week(m: Message):
    student = await get_student(m.from_user.id)
    if not student or not student.get("faculty") or not student.get("group"):
        await m.answer("Сначала настрой профиль: /start")
        return
    data = await get_schedule(student["faculty"], student["group"])
    if not data:
        await m.answer(
            "Для этой группы пока нет распознанного расписания. "
            "Возможно, PDF имеет нестандартную таблицу — администратору нужно настроить парсер."
        )
        return
    await m.answer(data[:3900])

@dp.message(Command("refresh"))
async def refresh(m: Message):
    await m.answer("Проверяю официальную страницу расписания…")
    changed = await refresh_all(bot)
    await m.answer(f"Проверка завершена. Новых/изменённых файлов: {changed}.")

@dp.message(Command("help"))
async def help_cmd(m: Message):
    await m.answer("/start — выбрать факультет и группу\\n/week — расписание\\n/refresh — проверить источник")

async def main():
    logging.basicConfig(level=logging.INFO)
    await init_db()
    await refresh_all(bot)
    start_scheduler(bot)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
