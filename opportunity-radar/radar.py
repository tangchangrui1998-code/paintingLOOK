"""Stable CLI used by daily schedules and existing local scripts."""
from datetime import datetime, timedelta

from backend.cli import main
from backend.common import ROOT, UTC, TZ, check_url, run_lock, stamp, write
from backend.collectors.feeds import collect, refresh_scout, store
from backend.database import connect
from backend.reports.snapshot import load_reviews, render

if __name__ == "__main__":
    raise SystemExit(main())
