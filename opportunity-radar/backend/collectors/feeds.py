"""Fetch each feed independently. Persist dated evidence and per-source receipts."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import sys
from urllib.error import HTTPError

from .sources import PartialFeed, SOURCES, failure_reason
from .domain_queries import SAMPLES
from . import forums, scout
from ..common import ROOT, UTC, check_url, stamp, write


def _record(db, now, source, examined, added, ok, detail, domain):
    receipt = db.execute("INSERT INTO runs VALUES(NULL,?,?,?,?,?,?)",
                         (now, source, examined, added, int(ok), detail))
    db.execute("INSERT INTO run_scopes(run_id,domain) VALUES(?,?)", (receipt.lastrowid, domain))


def receipts(db, domain="all"):
    """Keep unlabelled history global. An all-domain query covers each sampled domain."""
    # A read-only CLI status request may precede the first upgraded server start.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='run_scopes'").fetchone():
        if domain != "all":
            return []
        return [dict(row, domain=None, last_success=None) for row in db.execute("""
            SELECT * FROM runs WHERE id IN (SELECT max(id) FROM runs GROUP BY source)
            ORDER BY source""")]
    return [dict(row) for row in db.execute("""
        WITH latest AS (
            SELECT r.source, max(r.id) AS attempt, max(CASE WHEN r.ok THEN r.id END) AS success
            FROM runs r LEFT JOIN run_scopes s ON s.run_id=r.id
            WHERE ?='all' OR s.domain=? OR (s.domain='all' AND ?!='未分类')
            GROUP BY r.source
        )
        SELECT r.*, s.domain, good.started AS last_success
        FROM latest l JOIN runs r ON r.id=l.attempt
        LEFT JOIN run_scopes s ON s.run_id=r.id LEFT JOIN runs good ON good.id=l.success
        ORDER BY r.source""", (domain, domain, domain)) if forums.applies(row["source"], domain)]


def store(db, source, rows, start, current, detail, *, ok=True, domain="all"):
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
        _record(db, now, source, len(unique), added, ok, detail, domain)
    return len(unique), added


def enabled(domain, sources=None):
    # A missing preference (including old domain-only files) must never opt in.
    return [name for name in SOURCES if forums.applies(name, domain)
            and (name not in forums.FORUMS if sources is None else name in sources)]


def collect(db, now, days, domain="all", *, sources=None, samples=SAMPLES):
    start = now - timedelta(days=days)
    failures = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {}
        for name in enabled(domain, sources):
            if name in forums.FORUMS:
                detail = forums.cooldown(db, name, now)
                if detail:
                    with db:
                        _record(db, stamp(now), name, 0, 0, False, detail, domain)
                    failures += 1
                    print(name, detail, file=sys.stderr)
                    continue
            extra = {"samples": samples} if samples != SAMPLES and name in ("GitHub", "Hacker News") else {}
            tasks[name] = pool.submit(SOURCES[name], start, domain=domain, **extra)
        for name, task in tasks.items():
            try:
                try:
                    rows, detail = task.result()
                    ok = True
                except PartialFeed as exc:
                    rows, detail, ok = exc.rows, str(exc), False
                total, added = store(db, name, rows, start, now, detail, ok=ok, domain=domain)
                print(f"{name}: {total} matched, {added} new")
                if not ok:
                    failures += 1
                    print(name, detail, file=sys.stderr)
            except Exception as exc:
                failures += 1
                detail = failure_reason(exc)
                if name in forums.FORUMS and isinstance(exc, HTTPError):
                    with exc:
                        detail = forums.retry_detail(exc, datetime.now(UTC))
                with db:
                    _record(db, stamp(now), name, 0, 0, False, detail, domain)
                print(name, detail, file=sys.stderr)
    return failures


def refresh_scout(now, root=ROOT, domain="all"):
    try:
        result = scout.capture(root, now, write, domain=domain)
    except Exception as exc:
        print("GitHub discovery:", type(exc).__name__, file=sys.stderr)
        return dict(problems=["开源观察未更新"], sampled=0, checked=0)
    print("GitHub discovery:", result)
    return result
