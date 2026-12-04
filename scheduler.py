import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from source import refresh_all

log = logging.getLogger(__name__)
_scheduler = None

def start_scheduler(bot):
    global _scheduler
    if _scheduler and _scheduler.running:
        return _scheduler
    _scheduler = AsyncIOScheduler(timezone="Europe/Moscow")
    _scheduler.add_job(refresh_all, "interval", minutes=30, args=[bot], id="refresh_all",
                       replace_existing=True, max_instances=1)
    _scheduler.start()
    log.info("Планировщик обновления расписания запущен")
    return _scheduler
