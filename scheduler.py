import asyncio, logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from source import refresh_all

def start_scheduler(bot):
    scheduler = AsyncIOScheduler(timezone="Europe/Moscow")
    scheduler.add_job(lambda: asyncio.create_task(refresh_all(bot)), "interval", minutes=30)
    scheduler.start()
    logging.info("Schedule polling enabled: every 30 minutes")
