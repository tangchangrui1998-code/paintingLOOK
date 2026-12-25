"""Domestic experiments. Only this SQLite database stores private outcomes."""
from datetime import datetime
import json

from . import database, domestic, xianyu
from .common import TZ, check_url


class Invalid(ValueError):
    pass


class Conflict(Invalid):
    pass


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS cn_opportunities(
        id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)""")
    db.execute("""CREATE TABLE IF NOT EXISTS cn_trials(
        id INTEGER PRIMARY KEY, idea_id INTEGER NOT NULL REFERENCES cn_opportunities(id),
        hypothesis TEXT NOT NULL, stop_rule TEXT NOT NULL, goal TEXT NOT NULL, target REAL NOT NULL,
        url TEXT NOT NULL, observation INTEGER, revision INTEGER,
        opened_at TEXT NOT NULL, closed_at TEXT, decision TEXT, conclusion TEXT, result TEXT,
        version INTEGER NOT NULL DEFAULT 1,
        FOREIGN KEY(observation,revision) REFERENCES observation_evidence(item_id,revision))""")
    db.execute("""CREATE TABLE IF NOT EXISTS cn_trial_posts(
        post_key TEXT PRIMARY KEY NOT NULL,
        published_id INTEGER UNIQUE REFERENCES cn_published(id) ON DELETE SET NULL,
        trial_id INTEGER NOT NULL REFERENCES cn_trials(id))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS cn_protect_active_post
        BEFORE DELETE ON cn_published WHEN EXISTS(
            SELECT 1 FROM cn_trial_posts p JOIN cn_trials t ON t.id=p.trial_id
            WHERE p.published_id=OLD.id AND t.closed_at IS NULL)
        BEGIN SELECT RAISE(ABORT,'active trial'); END""")
    db.execute("""CREATE TABLE IF NOT EXISTS cn_trial_rounds(
        id INTEGER PRIMARY KEY, trial_id INTEGER NOT NULL REFERENCES cn_trials(id),
        listing_id INTEGER REFERENCES cn_xianyu_listings(id) ON DELETE SET NULL,
        item_key TEXT NOT NULL,
        title TEXT NOT NULL, price REAL NOT NULL, url TEXT NOT NULL,
        opened_at TEXT NOT NULL, baseline TEXT NOT NULL, include_history INTEGER NOT NULL,
        closed_at TEXT, final TEXT)""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS cn_one_live_round
                  ON cn_trial_rounds(item_key) WHERE closed_at IS NULL""")


def _now():
    return datetime.now(TZ).isoformat(timespec="microseconds")


def _finish(db, row):
    now = _now()
    values = xianyu.latest_metrics(db, row["listing_id"], now)
    base = {} if row["include_history"] else xianyu.latest_metrics(db, row["listing_id"], row["opened_at"])
    db.execute("UPDATE cn_trial_rounds SET closed_at=?,baseline=?,final=? WHERE id=?",
               (now, json.dumps(base), json.dumps(values), row["id"]))
    db.execute("UPDATE cn_trials SET version=version+1 WHERE id=?", (row["trial_id"],))


def finish_for_listing(db, listing_id):
    """Called in the same transaction as the price change or removal."""
    row = db.execute("SELECT * FROM cn_trial_rounds WHERE listing_id=? AND closed_at IS NULL",
                     (listing_id,)).fetchone()
    if row:
        _finish(db, row)


def _summary(db, trial_id):
    posts = [dict(r) for r in db.execute("""
        SELECT p.id,p.platform,p.kind,p.title,p.url,p.day,count(r.id) AS replies
        FROM cn_trial_posts a JOIN cn_published p ON p.id=a.published_id
        LEFT JOIN cn_replies r ON r.published_id=p.id WHERE a.trial_id=?
        GROUP BY p.id ORDER BY p.id DESC""", (trial_id,))]
    totals = {"posts": len(posts), "replies": sum(p["replies"] for p in posts)}
    rounds = []
    for row in db.execute("SELECT * FROM cn_trial_rounds WHERE trial_id=? ORDER BY id DESC", (trial_id,)):
        item = dict(row)
        base = json.loads(item["baseline"])
        final = json.loads(item.pop("final") or "null")
        if final is None:
            final = xianyu.latest_metrics(db, row["listing_id"], _now())
            if not row["include_history"]:
                # Late pre-start public checks belong to the baseline, never to this round.
                base.update(xianyu.latest_metrics(db, row["listing_id"], row["opened_at"]))
        item["baseline"] = base
        item["delta"] = {key: round(value - base.get(key, 0), 2) for key, value in final.items()}
        for key, delta in item["delta"].items():
            totals[key] = round(totals.get(key, 0) + delta, 2)
        rounds.append(item)
    return dict(posts=posts, rounds=rounds, totals=totals)


def _post_key(row):
    if row["kind"] == "评论":
        return "comment:" + row["url"]
    return domestic.content_key(row["platform"], row["url"])


def _feed(db):
    items = []
    for row in db.execute("""SELECT t.*,o.name AS idea FROM cn_trials t
                             JOIN cn_opportunities o ON o.id=t.idea_id ORDER BY t.id DESC"""):
        item = dict(row)
        if item["observation"]:
            live = db.execute("""SELECT s.url FROM observations o JOIN domestic_sources s
                                  ON o.identity='lead:' || s.lead_url WHERE o.id=?""",
                              (item["observation"],)).fetchone()
            if live:
                item["url"] = live["url"]
        result = item.pop("result")
        item.update(json.loads(result) if result else _summary(db, item["id"]))
        items.append(item)
    linked = dict(db.execute("SELECT post_key,trial_id FROM cn_trial_posts"))
    posts = []
    for row in db.execute("SELECT id,url,title,platform,kind,day FROM cn_published ORDER BY id DESC"):
        posts.append(dict(row, trial_id=linked.get(_post_key(row))))
    active = dict(db.execute("SELECT item_key,trial_id FROM cn_trial_rounds WHERE closed_at IS NULL"))
    started = {r[0] for r in db.execute("SELECT DISTINCT item_key FROM cn_trial_rounds")}
    listings = []
    for row in db.execute("""
        SELECT l.id,l.title,l.price,l.url,max(p.id) AS price_id,count(p.id) AS prices
        FROM cn_xianyu_listings l JOIN cn_xianyu_prices p ON p.listing_id=l.id
        GROUP BY l.id ORDER BY l.id DESC"""):
        key = domestic.content_key("闲鱼", row["url"])
        listings.append(dict(row, trial_id=active.get(key),
                             first_round=row["prices"] == 1 and key not in started))
    return dict(items=items, published=posts, listings=listings)


def feed(root):
    with database.session(root) as db:
        db.execute("BEGIN")
        return _feed(db)


def _text(value, limit, required=True):
    if (not isinstance(value, str) or len(value) > limit or (required and not value.strip()) or
            any(ord(c) < 32 and c not in "\t\n\r" or 0xd800 <= ord(c) <= 0xdfff for c in value)):
        raise Invalid("请核对必填内容和长度。")
    return value.strip()


def _number(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise Invalid("请核对实验和关联编号。")
    return value


def _create(db, data):
    name = _text(data.get("idea"), 300)
    hypothesis = _text(data.get("hypothesis"), 1000)
    stop = _text(data.get("stop_rule", ""), 500, False)
    target, goal = data.get("target"), data.get("goal")
    if (goal not in ("replies", "chats", "orders", "paid", "revenue") or
            type(target) not in (float, int) or not 0 < target <= 10**12 or
            round(target, 2 if goal == "revenue" else 0) != target):
        raise Invalid("请设置正数目标，金额最多两位小数，数量需为整数。")
    url = _text(data.get("url", ""), 2048, False)
    observation, revision = data.get("observation"), data.get("revision")
    if observation is not None or revision is not None:
        evidence = db.execute("SELECT url FROM observation_evidence WHERE item_id=? AND revision=?",
                              (_number(observation), _number(revision))).fetchone()
        if not evidence:
            raise Conflict("找不到这版审阅证据，请重新选择。")
        url = evidence["url"]
    if url:
        check_url(url)
    db.execute("INSERT OR IGNORE INTO cn_opportunities(name) VALUES(?)", (name,))
    return db.execute("""INSERT INTO cn_trials
        (idea_id,hypothesis,stop_rule,goal,target,url,observation,revision,opened_at)
        SELECT id,?,?,?,?,?,?,?,? FROM cn_opportunities WHERE name=?""",
                      (hypothesis, stop, goal, target, url, observation, revision, _now(), name)).lastrowid


def _start_round(db, trial_id, data):
    lid = _number(data.get("listing_id"))
    listing = db.execute("SELECT * FROM cn_xianyu_listings WHERE id=?", (lid,)).fetchone()
    prices = db.execute("SELECT count(*),max(id) FROM cn_xianyu_prices WHERE listing_id=?", (lid,)).fetchone()
    if not listing or _number(data.get("price_id")) != prices[1]:
        raise Conflict("宝贝或价格已改变，请刷新后再开一轮。")
    history = data.get("include_history", False)
    if type(history) is not bool:
        raise Invalid("请确认试价起点。")
    key = domestic.content_key("闲鱼", listing["url"])
    rounds = db.execute("""SELECT listing_id,closed_at,final FROM cn_trial_rounds
                           WHERE item_key=? ORDER BY id DESC""", (key,)).fetchall()
    if any(r["closed_at"] is None for r in rounds):
        raise Conflict("该宝贝还有试价进行中，请先结束上一轮。")
    if history and (rounds or prices[0] != 1):
        raise Conflict("只有从未关联、无改价记录的宝贝可以计入此前累计数据。")
    now = _now()
    baseline = {} if history else xianyu.latest_metrics(db, lid, now)
    if rounds and rounds[0]["listing_id"] != lid:
        previous = json.loads(rounds[0]["final"])
        if not baseline or previous.keys() - baseline.keys():
            raise Conflict("重新登记的宝贝请先核查并补齐上轮各项的累计数，再开始试价。")
    db.execute("""INSERT INTO cn_trial_rounds
        (trial_id,listing_id,item_key,title,price,url,opened_at,baseline,include_history) VALUES(?,?,?,?,?,?,?,?,?)""",
               (trial_id, lid, key, listing["title"], listing["price"], listing["url"], now,
                json.dumps(baseline), history))


def _update(db, trial_id, data):
    row = db.execute("SELECT version,closed_at FROM cn_trials WHERE id=?", (trial_id,)).fetchone()
    if not row or row["closed_at"] or row["version"] != _number(data.get("version")):
        raise Conflict("实验已变化或已结束，请刷新核对。")
    action = data["action"]
    if action == "link":
        pid = _number(data.get("published_id"))
        post = db.execute("SELECT * FROM cn_published WHERE id=?", (pid,)).fetchone()
        if not post:
            raise Conflict("登记已被删除。")
        if not db.execute("INSERT OR IGNORE INTO cn_trial_posts VALUES(?,?,?)", (_post_key(post), pid, trial_id)).rowcount:
            raise Conflict("这条发布已经归属于其他实验。")
    elif action == "unlink":
        if not db.execute("DELETE FROM cn_trial_posts WHERE trial_id=? AND published_id=?",
                          (trial_id, _number(data.get("published_id")))).rowcount:
            raise Conflict("发布关联已改变。")
    elif action == "start":
        _start_round(db, trial_id, data)
    elif action == "finish":
        active = db.execute("SELECT * FROM cn_trial_rounds WHERE trial_id=? AND id=? AND closed_at IS NULL",
                            (trial_id, _number(data.get("round_id")))).fetchone()
        if not active:
            raise Conflict("这轮试价已经结束。")
        _finish(db, active)
        return
    elif action == "close":
        if data.get("decision") not in ("继续投入", "调整方向", "停止验证"):
            raise Invalid("请选择实验结论。")
        conclusion = _text(data.get("conclusion"), 1000)
        for active in db.execute("SELECT * FROM cn_trial_rounds WHERE trial_id=? AND closed_at IS NULL",
                                 (trial_id,)).fetchall():
            _finish(db, active)
        result = json.dumps(_summary(db, trial_id), ensure_ascii=False)
        db.execute("UPDATE cn_trials SET decision=?,conclusion=?,closed_at=?,result=? WHERE id=?",
                   (data["decision"], conclusion, _now(), result, trial_id))
    db.execute("UPDATE cn_trials SET version=version+1 WHERE id=?", (trial_id,))


def change(root, data):
    allowed = {
        "create": {"idea", "hypothesis", "stop_rule", "goal", "target", "url", "observation", "revision"},
        "start": {"listing_id", "price_id", "include_history"}, "finish": {"round_id"},
        "link": {"published_id"}, "unlink": {"published_id"}, "close": {"decision", "conclusion"},
    }
    action = data.get("action")
    if not isinstance(action, str) or action not in allowed:
        raise Invalid("不支持的实验操作。")
    common = {"action"} if action == "create" else {"action", "id", "version"}
    if set(data) - common - allowed[action]:
        raise Invalid("实验字段无效。")
    with database.session(root) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if action == "create":
            trial_id = _create(db, data)
        else:
            trial_id = _number(data.get("id"))
            _update(db, trial_id, data)
        return dict(_feed(db), selected=trial_id)
