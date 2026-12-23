"""Fetch each feed independently. Persist dated evidence and per-source receipts."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import sys

from .sources import SOURCES
from . import scout
from ..common import ROOT, check_url, stamp, write


def store(db, source, rows, start, current, detail):
    unique = {}
    for url, published, title, body, state in rows:
        dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
        if start <= dt <= current:
            unique[check_url(url)] = (source, stamp(dt), title[:300], body[:900], state)
    now = stamp(current)
    added = 0
    with db:
        for url, fields in unique.items():
            added += db.execute("INSERT OR IGNORE INTO leads VALUES (?,?,?,?,?,?,?,?)",
                                (url, *fields, now, now)).rowcount
            db.execute("UPDATE leads SET title=?,excerpt=?,state=?,seen=? WHERE url=?",
                       (*fields[2:], now, url))
        db.execute("INSERT INTO runs VALUES(NULL,?,?,?,?,?,?)",
                   (now, source, len(unique), added, 1, detail))
    return len(unique), added


def collect(db, now, days):
    start = now - timedelta(days=days)
    failures = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {name: pool.submit(fn, start) for name, fn in SOURCES.items()}
        for name, task in tasks.items():
            try:
                rows, detail = task.result()
                total, added = store(db, name, rows, start, now, detail)
                print(f"{name}: {total} matched, {added} new")
            except Exception as exc:
                failures += 1
                detail = type(exc).__name__
                with db:
                    db.execute("INSERT INTO runs VALUES(NULL,?,?,?,?,?,?)",
                               (stamp(now), name, 0, 0, 0, detail))
                print(name, detail, file=sys.stderr)
    return failures


def refresh_scout(now, root=ROOT):
    try:
        result = scout.capture(root, now, write)
    except Exception as exc:
        print("GitHub discovery:", type(exc).__name__, file=sys.stderr)
        return dict(problems=["开源观察未更新"], sampled=0, checked=0)
    print("GitHub discovery:", result)
    return result
