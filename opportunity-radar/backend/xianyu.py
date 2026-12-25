"""闲鱼试价验证：登记宝贝、DSH 写回公开数字、用户回填成交。

The listing and its delivery must be real. DSH reads only the public item page
(views / wants / likes / comments); private chats, orders and money are entered
by the user. No order is placed, no message is sent and no listing is created.
"""
from datetime import date, datetime
import json
import math
import re
import sys
from urllib.parse import urlsplit

from . import cn_ids, database
from .common import TZ, check_url, stamp

PUBLIC = ("views", "wants", "likes", "comments")
MANUAL = ("chats", "orders", "paid", "refunds", "revenue")
CHECK_FIELDS = frozenset(("url", "checked_at", "note", *PUBLIC))
MAX_CHECKS = 60


class Invalid(ValueError):
    """A listing, manual update or DSH snapshot does not match the documented shape."""


class Conflict(ValueError):
    """An edited field has changed since the form was opened."""


def migrate(db):
    """Keep the old listing IDs and checks intact on first upgrade."""
    db.execute("""CREATE INDEX IF NOT EXISTS cn_xy_history
                  ON cn_xianyu_checks(listing_id,checked_at DESC,id DESC)""")
    db.execute("""CREATE TABLE IF NOT EXISTS cn_xianyu_prices(
                  id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL
                    REFERENCES cn_xianyu_listings(id) ON DELETE CASCADE,
                  changed_at TEXT NOT NULL, price REAL NOT NULL, offer TEXT NOT NULL,
                  title TEXT NOT NULL, day TEXT NOT NULL)""")
    db.execute("""CREATE INDEX IF NOT EXISTS cn_xy_prices
                  ON cn_xianyu_prices(listing_id,id DESC)""")
    # Earlier versions overwrote the price. This is the earliest known value,
    # not proof of the price at any point before the upgrade.
    db.execute("""INSERT INTO cn_xianyu_prices(listing_id,changed_at,price,offer,title,day)
                  SELECT id,?,price,offer,title,day FROM cn_xianyu_listings l
                  WHERE NOT EXISTS (SELECT 1 FROM cn_xianyu_prices p WHERE p.listing_id=l.id)""",
               (datetime.now(TZ).isoformat(),))


def _text(value, limit, name, *, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise Invalid(f"{name} 必须是字符串")
    if any(ord(ch) < 32 and ch not in "\t\n\r" for ch in value):
        raise Invalid(f"{name} 含控制字符")
    text = " ".join(value.split())
    if required and not text:
        raise Invalid(f"{name} 不能为空")
    if len(text) > limit:
        raise Invalid(f"{name} 超过 {limit} 字")
    return text


def _link(value):
    if not isinstance(value, str) or len(value) > 2048:
        raise Invalid("url 必须是闲鱼宝贝的 HTTPS 链接")
    try:
        url = check_url(value.strip())
    except ValueError:
        raise Invalid("url 必须是闲鱼宝贝的 HTTPS 链接") from None
    host = (urlsplit(url).hostname or "").lower()
    if not (host == "goofish.com" or host.endswith(".goofish.com")):
        raise Invalid("url 必须是 goofish.com 的宝贝链接")
    return url


def _day(value):
    if value in (None, ""):
        return datetime.now(TZ).date().isoformat()
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        raise Invalid("day 必须是 YYYY-MM-DD（北京时间）")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise Invalid("day 必须是有效日期") from None


def _when(value):
    if not isinstance(value, str) or not value.strip():
        raise Invalid("checked_at 必须是带时区的 ISO 时间")
    try:
        when = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise Invalid("checked_at 必须是带时区的 ISO 时间") from None
    if when.tzinfo is None:
        raise Invalid("checked_at 需要时区，例如 2026-12-24T14:20:00+08:00")
    try:
        return when.astimezone(TZ).isoformat()
    except OverflowError:
        raise Invalid("checked_at 时间超出范围") from None


def _price(value):
    if type(value) not in (int, float) or isinstance(value, float) and not math.isfinite(value):
        raise Invalid("price 必须是非负数字（元）")
    if not 0 <= value <= 10_000_000:
        raise Invalid("price 超出范围")
    return round(float(value), 2)


def _public(data):
    result = {}
    for key in PUBLIC:
        if data.get(key) is not None:
            number = data[key]
            if type(number) is not int or not 0 <= number <= 10**12:
                raise Invalid(f"{key} 必须是非负整数")
            result[key] = number
    return result


def _manual(data):
    result = {}
    for key in ("chats", "orders", "paid", "refunds"):
        if data.get(key) is not None:
            number = data[key]
            if type(number) is not int or not 0 <= number <= 10**12:
                raise Invalid(f"{key} 必须是非负整数")
            result[key] = number
    if data.get("revenue") is not None:
        number = data["revenue"]
        if type(number) not in (int, float) or not 0 <= number <= sys.float_info.max:
            raise Invalid("revenue 必须是非负数字（元）")
        result["revenue"] = round(float(number), 2)
    return result


def normalize_check(item):
    if not isinstance(item, dict):
        raise Invalid("每条核查必须是 JSON 对象")
    unknown = set(item) - CHECK_FIELDS
    if unknown:
        raise Invalid("不支持的字段：" + "、".join(sorted(unknown)))
    metrics = _public(item)
    if not metrics:
        raise Invalid("至少提供 views、wants、likes、comments 之一")
    return {"url": _link(item.get("url")), "checked_at": _when(item.get("checked_at")),
            "metrics": metrics, "note": _text(item.get("note"), 500, "note")}


def loads(text):
    if not isinstance(text, str) or not text.strip():
        raise Invalid("文件为空")
    try:
        data = json.loads(text)
    except ValueError:
        try:
            data = [json.loads(line) for line in text.splitlines() if line.strip()]
        except ValueError:
            raise Invalid("不是有效的 JSON") from None
    if isinstance(data, dict):
        data = data.get("items") if "items" in data else [data]
    if not isinstance(data, list) or not 0 < len(data) <= MAX_CHECKS:
        raise Invalid(f"一次需要 1–{MAX_CHECKS} 条核查")
    result = []
    for number, item in enumerate(data, 1):
        try:
            result.append(normalize_check(item))
        except Invalid as exc:
            raise Invalid(f"第 {number} 条：{exc}") from None
    return result


def load_file(path):
    if path == "-":
        text = sys.stdin.read(2_000_001)
    else:
        with open(path, encoding="utf-8") as handle:
            text = handle.read(2_000_001)
    if len(text) > 2_000_000:
        raise Invalid("文件超过 2 MB")
    return loads(text)


def record_checks(root, checks):
    """Store public page snapshots for registered listings. Never creates a listing."""
    added = 0
    with database.session(root) as db:
        with db:
            # Serialize the replay check with the insert, including concurrent
            # CLI runs. Keep older duplicate rows intact on upgrade.
            db.execute("BEGIN IMMEDIATE")
            for check in checks:
                listing = db.execute("SELECT id FROM cn_xianyu_listings WHERE url=?", (check["url"],)).fetchone()
                if listing is None:
                    raise Invalid("这个宝贝还没有登记，请先在「验证中心 · 闲鱼验证」登记：" + check["url"])
                previous = db.execute("""SELECT metrics FROM cn_xianyu_checks
                    WHERE listing_id=? AND checked_at=? AND source='dsh' AND note=?""",
                    (listing["id"], check["checked_at"], check["note"]))
                if any(json.loads(row["metrics"]) == check["metrics"] for row in previous):
                    continue
                db.execute("""INSERT INTO cn_xianyu_checks(listing_id,checked_at,source,metrics,note)
                              VALUES (?,?,'dsh',?,?)""",
                           (listing["id"], check["checked_at"],
                            json.dumps(check["metrics"], ensure_ascii=False), check["note"]))
                added += 1
    return {"checked": len(checks), "added": added}


def _history(db, listing_id):
    rows = db.execute("""SELECT id,checked_at,source,metrics,note FROM cn_xianyu_checks
                         WHERE listing_id=? ORDER BY checked_at DESC,id DESC LIMIT 30""", (listing_id,))
    history = []
    for row in rows:
        item = dict(row)
        item["metrics"] = json.loads(item["metrics"] or "{}")
        history.append(item)
    return history


def latest_metrics(db, listing_id, until=None, *, public_only=False):
    """Latest value per field up to and including the given instant.

    All checked_at values use the same +08:00 offset. The descending scan uses
    the history index and is independent of the visible page of recent checks.
    """
    sql = "SELECT metrics FROM cn_xianyu_checks WHERE listing_id=?"
    args = [listing_id]
    if until is not None:
        sql += " AND checked_at<=?"
        args.append(_when(until))
    if public_only:
        sql += " AND source='dsh'"
    fields = PUBLIC if public_only else PUBLIC + MANUAL
    values = {}
    for row in db.execute(sql + " ORDER BY checked_at DESC,id DESC", args):
        for key, value in json.loads(row[0]).items():
            if key in fields:
                values.setdefault(key, value)
        if len(values) == len(fields):
            break
    return values


def public_feed(root):
    """Minimal handoff for the public-page reader. No manual counts or notes."""
    with database.session(root) as db:
        db.execute("BEGIN")
        items = [dict(row) for row in db.execute("""
            SELECT l.id,l.url,(SELECT MAX(checked_at) FROM cn_xianyu_checks
                WHERE listing_id=l.id AND source='dsh') AS checked_at
            FROM cn_xianyu_listings l ORDER BY l.id DESC""")]
        for item in items:
            item["metrics"] = latest_metrics(db, item["id"], public_only=True)
    return {"items": items}


def feed(root):
    with database.session(root) as db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT id,url,title,price,offer,day,created_at
                             FROM cn_xianyu_listings ORDER BY id DESC""")
        items = []
        for row in rows:
            item = dict(row)
            item["history"] = _history(db, item["id"])
            item["history_count"] = db.execute("SELECT count(*) FROM cn_xianyu_checks WHERE listing_id=?",
                                               (item["id"],)).fetchone()[0]
            item["metrics"] = latest_metrics(db, item["id"])
            item["price_history"] = [dict(row) for row in db.execute("""
                SELECT id,changed_at,price,offer,title,day FROM cn_xianyu_prices
                WHERE listing_id=? ORDER BY id DESC""", (item["id"],))]
            item["updated_at"] = item["history"][0]["checked_at"] if item["history"] else item["created_at"]
            items.append(item)
    return {"items": items}


def _register(root, data):
    unknown = set(data) - {"action", "url", "title", "price", "offer", "day"}
    if unknown:
        raise Invalid("不支持的字段：" + "、".join(sorted(unknown)))
    url = _link(data.get("url"))
    title = _text(data.get("title"), 300, "title", required=True)
    price = _price(data.get("price"))
    offer = _text(data.get("offer"), 500, "offer")
    day = _day(data.get("day"))
    with database.session(root) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT id,price,offer,day FROM cn_xianyu_listings WHERE url=?", (url,)).fetchone()
            if old:
                if "day" not in data:
                    day = old["day"]
                if "offer" not in data:
                    offer = old["offer"]
                if old["price"] != price or old["offer"] != offer:
                    from . import cn_trials
                    cn_trials.finish_for_listing(db, old["id"])
                db.execute("""UPDATE cn_xianyu_listings SET title=?,price=?,offer=?,day=?
                              WHERE id=?""", (title, price, offer, day, old["id"]))
                listing_id = old["id"]
            else:
                listing_id = cn_ids.next_id(db, "cn_xianyu_listings")
                db.execute("""INSERT INTO cn_xianyu_listings(id,url,title,price,offer,day,created_at)
                              VALUES (?,?,?,?,?,?,?)""",
                           (listing_id, url, title, price, offer, day, stamp(datetime.now(TZ))))
            if not old or old["price"] != price or old["offer"] != offer:
                db.execute("""INSERT INTO cn_xianyu_prices(listing_id,changed_at,price,offer,title,day)
                              VALUES (?,?,?,?,?,?)""",
                           (listing_id, datetime.now(TZ).isoformat(), price, offer, title, day))
    return listing_id


def _metrics_change(root, data):
    unknown = set(data) - {"action", "id", "note", "expected", *MANUAL}
    if unknown:
        raise Invalid("不支持的字段：" + "、".join(sorted(unknown)))
    if type(data.get("id")) is not int or not 0 < data["id"] < 2**63:
        raise Invalid("id 必须是登记编号")
    metrics = _manual(data)
    if not metrics:
        raise Invalid("至少填写一个回填数字")
    note = _text(data.get("note"), 500, "note")
    if "expected" in data:
        expected = data["expected"]
        if not isinstance(expected, dict) or expected.keys() != metrics.keys():
            raise Invalid("请提供所有改动字段的原值")
        _manual(expected)
    with database.session(root) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM cn_xianyu_listings WHERE id=?", (data["id"],)).fetchone():
                raise LookupError("未找到这个宝贝")
            if "expected" in data:
                latest = latest_metrics(db, data["id"])
                if any(latest.get(key) != value for key, value in expected.items()):
                    raise Conflict("这些数字已在其他页面改动。请核对最新值后重新填写。")
            when = datetime.now(TZ).isoformat()
            db.execute("""INSERT INTO cn_xianyu_checks(listing_id,checked_at,source,metrics,note)
                          VALUES (?,?,'user',?,?)""",
                       (data["id"], when, json.dumps(metrics, ensure_ascii=False), note))
    return feed(root)


def _remove(root, data):
    from . import cn_trials

    if type(data.get("id")) is not int or not 0 < data["id"] < 2**63:
        raise Invalid("id 必须是登记编号")
    with database.session(root) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            cn_trials.finish_for_listing(db, data["id"])
            changed = db.execute("DELETE FROM cn_xianyu_listings WHERE id=?", (data["id"],)).rowcount
    if not changed:
        raise LookupError("未找到这个宝贝")
    return feed(root)


def change(root, data):
    if not isinstance(data, dict):
        raise Invalid("请求格式无效")
    action = data.get("action")
    if action == "register":
        listing_id = _register(root, data)
        return {"id": listing_id, **feed(root)}
    if action == "metrics":
        return _metrics_change(root, data)
    if action == "delete":
        return _remove(root, data)
    raise Invalid("不支持的操作")
