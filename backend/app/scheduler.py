"""Standalone scheduler process:  python -m app.scheduler
Runs independently of the API and of Excel. Times are in APP_TIMEZONE."""
import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from .config import get_settings
from .db import init_engine
from . import jobs


def main():
    logging.basicConfig(level=logging.INFO)
    cfg = get_settings(); init_engine(cfg.database_url)
    sch = BlockingScheduler(timezone=cfg.timezone)
    safe = lambda f: (lambda: _guard(f))
    sch.add_job(safe(jobs.fetch_daily_fixtures), "cron", hour="5,9,13,17", minute=0, id="fixtures", max_instances=1)
    sch.add_job(safe(jobs.reprocess_today), "cron", hour="*", minute=30, id="reprocess", max_instances=1)
    sch.add_job(safe(jobs.settle), "cron", hour="*/3", minute=10, id="settle", max_instances=1)
    sch.start()


def _guard(fn):
    try:
        logging.info("job %s -> %s", fn.__name__, fn())
    except Exception:
        logging.exception("job %s failed", fn.__name__)


if __name__ == "__main__":
    main()
