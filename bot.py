from schedule_data import READY_SCHEDULES


def week_kb(group: str):
    kb = InlineKeyboardBuilder()
    kb.button(text="1–3 неделя", callback_data=f"wk:{group}:1-3")
    kb.button(text="2–4 неделя", callback_data=f"wk:{group}:2-4")
    kb.adjust(2)
    return kb.as_markup()


@dp.message(Command("week"))
async def week(message: Message):
    student = await get_student(message.from_user.id)
    if not student or not student.get("faculty") or not student.get("group_name"):
        await message.answer("Сначала настрой профиль: /start")
        return

    group = student["group_name"].upper().replace("P", "Р")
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
        await message.answer(result[start:start+3900])


@dp.callback_query(F.data.startswith("wk:"))
async def choose_week(callback: CallbackQuery):
    _, group, period = callback.data.split(":", 2)
    text = READY_SCHEDULES.get(group, {}).get(period)
    if not text:
        await callback.answer("Расписание на этот период не найдено", show_alert=True)
        return
    await callback.answer()
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=week_kb(group),
    )
