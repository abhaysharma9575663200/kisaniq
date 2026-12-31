"""Scheduled jobs — the automated KisanIQ loop.

weekly_cycle() runs the whole pipeline hands-off:
    1. ingest recent AGMARKNET prices (top up the last ~20 days),
    2. backfill any now-settled prediction actuals (predicted-vs-actual proof),
    3. generate fresh t+7 / t+14 forecasts for every active pair.

Two ways to drive it:
    python -m app.jobs run            # run one cycle now, then exit
    python -m app.jobs schedule       # stay up, run weekly via APScheduler

In production the same weekly_cycle() is also exposed to a GitHub Actions cron via
an internal endpoint (built with the web app) so it survives container sleep — the
APScheduler path is the local/always-on option.
"""

import logging
import sys

log = logging.getLogger("kisaniq.jobs")

INGEST_DAYS_BACK = 20      # weekly top-up; idempotent so overlap is harmless
WEEKLY_DAY = "mon"
WEEKLY_HOUR = 6            # 06:00 server time Monday


def weekly_cycle() -> None:
    from app.modules.sync import ingest, backfill_actuals
    from app.modules.forecast import predict

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    log.info("weekly_cycle START")

    log.info("step 1/3 — ingest recent prices")
    ingest.run(INGEST_DAYS_BACK)

    log.info("step 2/3 — backfill settled actuals")
    backfill_actuals.run(commit=True)

    log.info("step 3/3 — generate fresh forecasts")
    predict.run(commit=True)

    log.info("weekly_cycle DONE")


def schedule() -> None:
    """Block and run weekly_cycle on a cron schedule (local always-on host)."""
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.cron import CronTrigger

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    sched = BlockingScheduler(timezone="Asia/Kolkata")
    sched.add_job(weekly_cycle, CronTrigger(day_of_week=WEEKLY_DAY, hour=WEEKLY_HOUR),
                  id="weekly_cycle", max_instances=1, coalesce=True)
    log.info("scheduler up — weekly_cycle every %s %02d:00 IST. Ctrl+C to stop.",
             WEEKLY_DAY, WEEKLY_HOUR)
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("scheduler stopped.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "schedule":
        schedule()
    else:
        weekly_cycle()
