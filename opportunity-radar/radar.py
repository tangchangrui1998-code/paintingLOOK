"""Local research pipeline. Only 'collect' uses the network."""
import argparse
import fcntl
from contextlib import contextmanager
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from sources import SOURCES
import intel
import outreach
import validation
import scout

ROOT = Path(__file__).resolve().parent
TZ = timezone(timedelta(hours=8))
UTC = timezone.utc


def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS leads(
      url TEXT PRIMARY KEY, source TEXT NOT NULL, published TEXT NOT NULL,
      title TEXT NOT NULL, excerpt TEXT NOT NULL, state TEXT,
      discovered TEXT NOT NULL, seen TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS by_date ON leads(published);
    CREATE TABLE IF NOT EXISTS runs(
      id INTEGER PRIMARY KEY, started TEXT NOT NULL, source TEXT NOT NULL,
      examined INTEGER, added INTEGER, ok INTEGER, detail TEXT
    );
    """)
    return db


def stamp(when):
    return when.astimezone(UTC).isoformat(timespec='seconds')


def check_url(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or any(c.isspace() or c in "<>\\" for c in url)):
        raise ValueError("expected an HTTPS source link")
    return url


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
                detail = f"{type(exc).__name__}: {str(exc)[:180]}"
                with db:
                    db.execute("INSERT INTO runs VALUES(NULL,?,?,?,?,?,?)",
                               (stamp(now), name, 0, 0, 0, detail))
                print(name, detail, file=sys.stderr)
    return failures


def refresh_scout(now):
    try:
        result = scout.capture(ROOT, now, write)
    except Exception as exc:
        print("GitHub discovery:", type(exc).__name__, file=sys.stderr)
        return dict(problems=["开源观察未更新"], sampled=0, checked=0)
    print("GitHub discovery:", result)
    return result


def load_reviews(folder):
    reviews = []
    for path in sorted(folder.glob("????-??-??.json"), reverse=True):
        datetime.strptime(path.stem, "%Y-%m-%d")
        report = json.loads(path.read_text(encoding="utf8"))
        for key in ("decision", "coverage"):
            assert_text(report[key])
        if not isinstance(report["items"], list) or len(report["items"]) > 3:
            raise ValueError("expected 0–3 findings")
        for item in report["items"]:
            for key in ("topic", "problem", "alternative", "payment", "next"):
                assert_text(item[key])
            if item["verdict"] not in ("观察", "验证", "放弃"):
                raise ValueError("unknown verdict")
            if not item["links"]:
                raise ValueError("evidence required")
            for label, url in item["links"]:
                assert_text(label)
                check_url(url)
        reviews.append(dict(report, date=path.stem))
    return reviews


def assert_text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected nonempty text")


def write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf8", dir=path.parent, delete=False, suffix=".tmp") as tmp:
        tmp.write(body)
    Path(tmp.name).replace(path)


def markdown(review):
    lines = ["# AI 视频创作者需求观察 · " + review["date"], review["decision"], review["coverage"]]
    for item in review["items"]:
        lines.extend(["## " + item["topic"] + " · " + item["verdict"], item["problem"],
                      "现有方案　" + item["alternative"], "付费证据　" + item["payment"],
                      "下一步　" + item["next"], " · ".join(f"[{k}]({v})" for k,v in item["links"])])
    return "\n\n".join(lines) + "\n"


def render(db, now, root=ROOT, *, finalize=False):
    reports = root/"reports"
    reviews = load_reviews(root/"reviews")
    sources = [dict(r) for r in db.execute("""
        SELECT * FROM runs WHERE id IN (SELECT max(id) FROM runs GROUP BY source)
        ORDER BY source""")]
    leads = [dict(r) for r in db.execute("""
        SELECT * FROM leads WHERE published>=? AND published<=? ORDER BY published DESC""",
        (stamp(now-timedelta(days=90)), stamp(now)))]
    # Keep evidence from the web separate from unreviewed API matches.
    data = {"reviews": reviews, "sources": sources, "leads": leads,
            "generated": now.astimezone(TZ).strftime("%Y-%m-%d %H:%M")}
    ledger=intel.load(root/"intel",now.astimezone(TZ).date(),check_url)
    data.update(ledger, clock=stamp(now))
    cases=root/'intel/reelpreflight.json'
    data['cases']=json.loads(cases.read_text(encoding='utf8')) if cases.exists() else []
    for case in data['cases']:
        check_url(case['url'])
    data['validation']=validation.cached(root/'data/validation.json')
    write(reports/"weekly.md", intel.week(ledger))
    write(reports/"research.json", json.dumps(ledger,ensure_ascii=False,indent=2))
    template = (root/"dashboard.html.in").read_text(encoding="utf8")
    if (root/"market.js").exists():
        template=template.replace("__MARKET__", (root/"market.js").read_text())
    if (root/"validation.js").exists():
        template=template.replace("__VALIDATION__", (root/"validation.js").read_text())
    # Local-only discussion queue. Neither new drafts nor the UI go into the mirror.
    local = template
    if '__OUTREACH_TAB__' in template:
        local = local.replace('__OUTREACH_TAB__','<button id="outreach">获客中心</button>')
        for ext in ('css','js'):
            local = local.replace('__OUTREACH_'+ext.upper()+'__',(root/('outreach.'+ext)).read_text(encoding='utf8'))
        template = template.replace('__OUTREACH_TAB__','').replace('__OUTREACH_CSS__','').replace('__OUTREACH_JS__','')
    discovery = scout.load(root,now.astimezone(TZ).date(),check_url)
    for ext in ('css','js'):
        tag = '__SCOUT_'+ext.upper()+'__'
        path = root/('scout.'+ext)
        local = local.replace(tag,path.read_text(encoding='utf8') if path.exists() else '')
        template = template.replace(tag,'')
    write(reports/'discovery.json',json.dumps(discovery,ensure_ascii=False,indent=2))
    payload = json.dumps(dict(data,outreach=outreach.queue(data),discovery=discovery), ensure_ascii=False).replace("<", "\\u003c")
    write(reports/"index.html", local.replace("__DATA__", payload))
    daily = [x for x in leads if x["published"] >= stamp(now-timedelta(hours=24))]
    write(reports/"last24h.json", json.dumps(daily, ensure_ascii=False, indent=2))
    # Include late-indexed material even when the publication predates the daily window.
    cutoff = stamp(now-timedelta(hours=26))
    inbox = [x for x in leads if x["discovered"] >= cutoff and x["published"] >= stamp(now-timedelta(days=7))]
    write(reports/"inbox.json", json.dumps(inbox, ensure_ascii=False, indent=2))
    for review in reviews:
        write(reports/(review['date']+".md"), markdown(review))
    # Only a completed daily review can replace the last uploadable snapshot.
    # In particular, the preliminary collect and manual pulls cannot publish it.
    if finalize and reviews and reviews[0]['date'] == data['today']:
        mirror = dict(data, mirror=True, sources=[
            dict(r, detail=r["detail"] if r["ok"] else "采集失败，详情请在本机查看")
            for r in sources])
        body = json.dumps(mirror, ensure_ascii=False).replace("<", "\\u003c")
        page = template.replace("__DATA__", body)
        page = page.replace("<head>", '<head><meta name="robots" content="noindex,nofollow">'
                            '<meta name="referrer" content="no-referrer">', 1)
        write(reports/"aliyun/index.html", "<!-- opportunity-radar-static-v1 -->\n" + page)
    print("Last 24h:", dict(Counter(x["source"] for x in daily)))
    print("90 days:", len(leads), "raw matches |", len(reviews), "reports")
    print(reports/"index.html")


@contextmanager
def run_lock():
    (ROOT/"data").mkdir(exist_ok=True)
    with (ROOT/"data"/"run.lock").open("a") as fp:
        fcntl.flock(fp,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["collect","render"])
    parser.add_argument("--days", type=int, choices=range(1,15), default=7)
    args = parser.parse_args()
    (ROOT/"data").mkdir(exist_ok=True)
    db = connect(ROOT/"data"/"radar.sqlite")
    try:
        failures = 0
        if args.action=="collect":
            failures = collect(db, datetime.now(UTC), args.days)
            failures += bool(refresh_scout(datetime.now(UTC))['problems'])
        render(db, datetime.now(UTC), finalize=args.action=="render")
        return 2 if failures else 0
    finally:
        db.close()


if __name__ == "__main__":
    with run_lock():
        sys.exit(main())
