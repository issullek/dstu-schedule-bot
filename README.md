# Telegram-бот расписания ДГТУ

## Render Web Service

В корне репозитория должны лежать `bot.py`, `db.py`, `source.py`, `scheduler.py`,
`faculties.py`, `requirements.txt` и `.python-version`.

**Build Command**
```bash
pip install -r requirements.txt
```

**Start Command**
```bash
python bot.py
```

Переменные окружения Render:
- `BOT_TOKEN` — токен от @BotFather (секрет, никому не отправлять)
- `RENDER_EXTERNAL_URL` — Render задаёт автоматически для Web Service
- `PORT` — Render задаёт автоматически

Не запускайте этот webhook-вариант как Background Worker или через `dp.start_polling()`.

После деплоя в Logs ожидается `WEBHOOK_READY`. При отправке `/start` должны появляться
`HTTP webhook request: POST /telegram-webhook` и `Входящее сообщение`.

## Ограничения прототипа

Парсер ищет PDF-ссылки на `https://dstu.ru/raspisanie` по названию факультета и извлекает
текст через pdfplumber. Он не гарантирует правильное восстановление расписания из сложных
таблиц PDF. Сопоставление PDF с факультетами и выдачу для конкретной группы нужно проверить
на актуальных документах ДГТУ.

На бесплатном Render файловая SQLite-база может сбрасываться при перезапуске/пересоздании
экземпляра. Для постоянного хранения нужен подключённый диск или внешняя база данных.
Бесплатный Web Service может засыпать после периода бездействия.
