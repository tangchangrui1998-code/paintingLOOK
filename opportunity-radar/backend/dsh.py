"""Local DSH task sheets. The scheduler never logs into or posts on platforms."""
from datetime import datetime, timedelta
import json

from . import database
from .common import TZ


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS cn_dsh_plan(
        id INTEGER PRIMARY KEY CHECK(id=1), config TEXT NOT NULL, next_at TEXT,
        version INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS cn_dsh_sheets(
        id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, trigger TEXT NOT NULL,
        payload TEXT NOT NULL, finished_at TEXT, outcome TEXT)""")


class Invalid(ValueError):
    pass


class Conflict(Invalid):
    pass


PLATFORMS = ("小红书", "知乎", "闲鱼")
DEFAULT = dict(enabled=False, hours=24, platforms=list(PLATFORMS),
               queries=["AI 视频 报价", "视频剪辑 返工"], per_platform=3)


def _validate(data):
    if not isinstance(data, dict) or set(data) != set(DEFAULT):
        raise Invalid("请核对任务配置字段。")
    platforms = data["platforms"]
    if (not isinstance(platforms, list) or not platforms or any(p not in PLATFORMS for p in platforms)
            or len(set(platforms)) != len(platforms)):
        raise Invalid("请至少选一个平台，每个平台只能选一次。")
    queries = data["queries"]
    if (not isinstance(queries, list) or len(queries) > 30 or
            any(not isinstance(q, str) or not 1 <= len(q.strip()) <= 100 or
                any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff for c in q) for q in queries)):
        raise Invalid("每行一个关键词，最多 30 行，每行最多 100 字。")
    if (type(data["enabled"]) is not bool or type(data["hours"]) is not int or
            data["hours"] not in (1, 3, 6, 12, 24, 48) or
            type(data["per_platform"]) is not int or not 1 <= data["per_platform"] <= 20):
        raise Invalid("请核对定时间隔和采集数量。")
    return dict(data, queries=list(dict.fromkeys(q.strip() for q in queries)))


def _plan(db):
    row = db.execute("SELECT * FROM cn_dsh_plan WHERE id=1").fetchone()
    if not row:
        return dict(config=DEFAULT, next_at=None, version=0)
    return dict(config=json.loads(row["config"]), next_at=row["next_at"], version=row["version"])


def _pending(db):
    row = db.execute("SELECT * FROM cn_dsh_sheets WHERE finished_at IS NULL ORDER BY id LIMIT 1").fetchone()
    return dict(json.loads(row["payload"]), id=row["id"], created_at=row["created_at"],
                trigger=row["trigger"]) if row else None


def _feed(db):
    logs = [dict(row) for row in db.execute("""SELECT id,created_at,trigger,finished_at,outcome
        FROM cn_dsh_sheets WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 10""")]
    return dict(_plan(db), pending=_pending(db), recent=logs)


def feed(root):
    with database.session(root) as db:
        db.execute("BEGIN")
        return _feed(db)


def _tasks(db, config, now, manual):
    # Serialize only fields needed for public checks. Never copy private text,
    # account details, saved drafts, sales numbers or experiment notes into DSH.
    queries = config["queries"]
    platforms = config["platforms"]
    cycle = db.execute("SELECT count(*) FROM cn_dsh_sheets").fetchone()[0]
    search = [dict(platform=p, query=queries[cycle % len(queries)], limit=config["per_platform"])
              for p in platforms] if queries else []
    cutoff = now - timedelta(hours=config["hours"])

    def due(rows):
        result = []
        for row in rows:
            if row["platform"] not in platforms:
                continue
            if manual or not row["checked_at"] or datetime.fromisoformat(row["checked_at"]) <= cutoff:
                result.append(dict(row))
            if len(result) == 60:
                break
        return result

    posts = due(db.execute("""SELECT p.id,p.platform,p.url,max(c.checked_at) AS checked_at
        FROM cn_published p LEFT JOIN cn_checks c ON c.published_id=p.id
        GROUP BY p.id ORDER BY checked_at,p.id"""))
    listings = due(db.execute("""SELECT l.id,'闲鱼' AS platform,l.url,max(c.checked_at) AS checked_at
        FROM cn_xianyu_listings l LEFT JOIN cn_xianyu_checks c
        ON c.listing_id=l.id AND c.source='dsh' GROUP BY l.id ORDER BY checked_at,l.id"""))
    return dict(search=search, cn_check=posts, xianyu_check=listings)


def _schedule(db, now, manual=False):
    plan = _plan(db)
    config = plan["config"]
    if not manual and (not config["enabled"] or now < datetime.fromisoformat(plan["next_at"])):
        return
    # A pending sheet owns its slot. A sleeping laptop only catches up once.
    if not _pending(db):
        payload = _tasks(db, config, now, manual)
        if any(payload.values()):
            db.execute("INSERT INTO cn_dsh_sheets(created_at,trigger,payload) VALUES(?,?,?)",
                       (now.isoformat(), "manual" if manual else "schedule",
                        json.dumps(payload, ensure_ascii=False)))
        elif manual:
            raise Invalid("没有可核查的登记。请先填写检索词或登记发布与试价链接。")
    if config["enabled"]:
        db.execute("UPDATE cn_dsh_plan SET next_at=? WHERE id=1",
                   ((now + timedelta(hours=config["hours"])).isoformat(),))


def tick(root, now=None):
    now = now or datetime.now(TZ)
    with database.session(root) as db, db:
        row = db.execute("SELECT next_at FROM cn_dsh_plan WHERE id=1").fetchone()
        if row and row[0] and datetime.fromisoformat(row[0]) <= now:
            db.execute("BEGIN IMMEDIATE")
            _schedule(db, now)
        return _pending(db)


def change(root, data, now=None):
    now = now or datetime.now(TZ)
    action = data.get("action")
    with database.session(root) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if action == "save" and set(data) == {"action", "version", "config"}:
            version = _plan(db)["version"]
            if type(data["version"]) is not int or data["version"] != version:
                raise Conflict("计划已在别处更新，请刷新后再试。")
            config = _validate(data["config"])
            due = (now + timedelta(hours=config["hours"])).isoformat() if config["enabled"] else None
            db.execute("INSERT OR REPLACE INTO cn_dsh_plan VALUES(1,?,?,?)",
                       (json.dumps(config, ensure_ascii=False), due, version + 1))
        elif data == {"action": "generate"}:
            if _pending(db):
                raise Conflict("请先完成或跳过上一张任务单。")
            _schedule(db, now, manual=True)
        elif (action in ("done", "skip") and set(data) == {"action", "id"}
              and type(data.get("id")) is int and 0 < data["id"] < 2**63):
            if not db.execute("""UPDATE cn_dsh_sheets SET finished_at=?,outcome=?,payload='{}'
                                  WHERE id=? AND finished_at IS NULL""",
                              (now.isoformat(), action, data["id"])).rowcount:
                raise Conflict("任务单已处理或不存在。")
        else:
            raise Invalid("请检查任务操作。")
        return _feed(db)
