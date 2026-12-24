"""Read only aggregate counts from ReelPreflight. Never return Wrangler output to the browser."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent / "takepilot"
CACHE = ROOT / "data/validation.json"
TZ = timezone(timedelta(hours=8))
CHANNELS = set("reddit discord youtube x github forum friend direct other unknown".split())
COUNTS = "visits started finished pricing signups testers yes_19 maybe no feedback orphan_sessions".split()

# Attribute a session to its first view, including events that cross midnight.
# Anonymous events are deliberately never joined to individual requests.
QUERY = """
WITH sessions AS (
 SELECT session, COALESCE(MAX(CASE WHEN event='view' THEN channel END),MIN(channel)) AS channel,
        COALESCE(MIN(CASE WHEN event='view' THEN created END),MIN(created)) AS opened,
        MAX(event='view') AS viewed, MAX(event='demo_start') AS started,
        MAX(event='demo_complete') AS finished, MAX(event='pricing') AS pricing
 FROM events WHERE created >= unixepoch('now','+8 hours','start of day','-29 days','-8 hours')
 GROUP BY session
), counts AS (
 SELECT date(opened,'unixepoch','+8 hours') day,channel,SUM(viewed) visits,
        SUM(viewed*started) started,SUM(viewed*finished) finished,SUM(viewed*pricing) pricing,
        SUM(1-viewed) orphan_sessions,
        0 signups,0 testers,0 yes_19,0 maybe,0 no,0 feedback
 FROM sessions GROUP BY day, channel
 UNION ALL
 SELECT date(consent_at,'unixepoch','+8 hours') day,channel,0,0,0,0,0,COUNT(*),
        SUM(trial),SUM(intent='Yes'),SUM(intent='Maybe'),SUM(intent='No'),
        SUM(length(trim(problem))>0)
 FROM requests WHERE consent_at >= unixepoch('now','+8 hours','start of day','-29 days','-8 hours')
 GROUP BY day, channel
)
SELECT day,channel,SUM(visits) visits,SUM(started) started,SUM(finished) finished,
       SUM(pricing) pricing,SUM(signups) signups,SUM(testers) testers,
       SUM(yes_19) yes_19,SUM(maybe) maybe,SUM(no) no,SUM(feedback) feedback,
       SUM(orphan_sessions) orphan_sessions
FROM counts GROUP BY day,channel ORDER BY day,channel
"""


def validate(snapshot):
    when = datetime.fromisoformat(snapshot["synced"])
    if when.tzinfo is None or not isinstance(snapshot["rows"], list):
        raise ValueError("Invalid snapshot")
    rows = []
    for row in snapshot["rows"]:
        # Older local snapshots predate the missing-view diagnostic.
        row = {"orphan_sessions": 0, **row}
        if row["channel"] not in CHANNELS or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',row['day']):
            raise ValueError("Unexpected dimension")
        if any(type(row[k]) is not int or row[k]<0 for k in COUNTS):
            raise ValueError("Invalid count")
        rows.append({k:row[k] for k in ["day","channel"]+COUNTS})
    return dict(synced=when.isoformat(), rows=rows)


def cached(path=CACHE):
    try:
        return validate(json.loads(path.read_text(encoding="utf8")))
    except (OSError,ValueError,TypeError,KeyError):
        return None


def node_path():
    # macOS Finder launches the dashboard without the shell's nvm PATH.
    candidates = [shutil.which('node'), '/opt/homebrew/bin/node', '/usr/local/bin/node']
    candidates.extend(sorted((Path.home()/'.nvm/versions/node').glob('v*/bin/node'), reverse=True))
    for node in candidates:
        if node and Path(node).is_file() and os.access(node, os.X_OK):
            return str(node)
    raise RuntimeError("Node not found")


def sync():
    node = node_path()
    env = dict(os.environ, CI="true", WRANGLER_HIDE_BANNER="true",
               WRANGLER_LOAD_DOT_ENV="false", WRANGLER_SEND_METRICS="false")
    env["PATH"] = str(Path(node).parent)+os.pathsep+env.get('PATH','')
    proc = subprocess.run([node,"node_modules/wrangler/bin/wrangler.js","d1","execute",
        "reelpreflight","--config","wrangler.deploy.jsonc","--remote","--json","--command",QUERY],
        cwd=PROJECT, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
    if proc.returncode:
        raise RuntimeError("D1 unavailable")
    responses = json.loads(proc.stdout)
    if len(responses)!=1 or responses[0].get("success") is not True or responses[0]["meta"]["rows_written"]!=0:
        raise ValueError("Expected a read-only response")
    snapshot = validate(dict(synced=datetime.now(TZ).isoformat(timespec='seconds'),
                             rows=responses[0]["results"]))
    CACHE.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile("w",dir=CACHE.parent,delete=False,encoding="utf8") as f:
        json.dump(snapshot,f)
    Path(f.name).replace(CACHE)
    return snapshot


if __name__ == '__main__':
    try:
        snapshot = sync()
    except Exception:
        raise SystemExit('同步失败，已保留旧快照。请检查网络、Wrangler 授权及部署配置。') from None
    print('D1 read-only',snapshot['synced'],{k: sum(row[k] for row in snapshot["rows"]) for k in COUNTS})
