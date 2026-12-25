"""国内（知乎 / 小红书）已登记内容的回复跟踪。

DSH reads a registered page in the user's browser and writes a check snapshot:
public reply text, counts and a status. The workbench marks replies read; this
module never opens a platform, sends a notification or marks a check by itself.
"""
from datetime import datetime
import hashlib
import json
import re
import sys
from urllib.parse import parse_qs, urlsplit

from . import cn_ids, database
from .common import TZ, check_url
from .domestic import METRICS

STATUSES = ("ok", "partial", "unavailable")
CHECK_FIELDS = frozenset(("url", "checked_at", "status", "metrics", "note", "replies"))
REPLY_FIELDS = frozenset(("comment_id", "author", "text", "posted_at", "url", "draft"))
MAX_CHECKS = 60
MAX_REPLIES = 500


class Invalid(ValueError):
    """A DSH check snapshot does not match the documented JSON shape."""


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


def _when(value):
    if not isinstance(value, str) or not value.strip():
        raise Invalid("checked_at 必须是带时区的 ISO 时间")
    try:
        when = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise Invalid("checked_at 必须是带时区的 ISO 时间") from None
    if when.tzinfo is None:
        raise Invalid("checked_at 需要时区，例如 2026-12-25T09:10:00+08:00")
    return when.astimezone(TZ).isoformat(timespec="seconds")


def _metrics(value):
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        raise Invalid("metrics 必须是对象")
    if set(value) - set(METRICS):
        raise Invalid("metrics 只支持 " + "、".join(METRICS))
    result = {}
    for key in METRICS:
        if value.get(key) is None:
            continue
        number = value[key]
        if type(number) is not int or not 0 <= number <= 10**12:
            raise Invalid(f"metrics.{key} 必须是非负整数")
        result[key] = number
    return result


def _link(value, name):
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or len(value) > 2048:
        raise Invalid(f"{name} 必须是 HTTPS 链接")
    try:
        return check_url(value.strip())
    except ValueError:
        raise Invalid(f"{name} 必须是 HTTPS 链接") from None


def _comment_id(url):
    # A note URL (including a search token) is often shared by every reply.
    # Only recognize links which actually identify a comment.
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    for key in ("comment_id", "commentId", "comment"):
        if key in query and re.fullmatch(r"[\w-]{1,128}", query[key][0]):
            return query[key][0]
    match = (re.search(r"/comments?/([\w-]{1,128})/?$", parts.path)
             or re.fullmatch(r"comment[-_:]([\w-]{1,128})", parts.fragment))
    return match[1] if match else ""


def _fingerprint(author, text, posted_at, comment_id=""):
    if comment_id:
        return "id:" + comment_id
    # "1 小时前" becomes "2 小时前" on the next run. Do not count it again.
    if re.match(r"^(刚刚|刚才|今天|昨天|前天|\d+\s*(?:秒|分钟?|小时|天|周|个月|年)\s*前)", posted_at):
        posted_at = ""
    raw = "\x1f".join((author, text, posted_at)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def migrate(db):
    db.execute("CREATE INDEX IF NOT EXISTS cn_check_time ON cn_checks(published_id,checked_at,id)")
    columns = {col[1] for col in db.execute("PRAGMA table_info(cn_replies)")}
    if "last_seen" not in columns:
        db.execute("ALTER TABLE cn_replies ADD COLUMN last_seen TEXT NOT NULL DEFAULT ''")
        db.execute("UPDATE cn_replies SET last_seen=first_seen")
    if "fallback" not in columns:
        db.execute("ALTER TABLE cn_replies ADD COLUMN fallback TEXT NOT NULL DEFAULT ''")
        # Keep historical duplicates and their read states intact.
        for row in db.execute("SELECT id,author,text,posted_at,url,fingerprint FROM cn_replies").fetchall():
            fallback = _fingerprint(row[1], row[2], row[3])
            key = row[5] if row[5].startswith("id:") else _fingerprint(row[1], row[2], row[3], _comment_id(row[4]))
            db.execute("UPDATE OR IGNORE cn_replies SET fingerprint=?,fallback=? WHERE id=?",
                       (key, fallback, row[0]))
    db.execute("CREATE INDEX IF NOT EXISTS cn_reply_fallback ON cn_replies(published_id,fallback)")


def _reply(item):
    if not isinstance(item, dict):
        raise Invalid("每条回复必须是 JSON 对象")
    unknown = set(item) - REPLY_FIELDS
    if unknown:
        raise Invalid("不支持的字段：" + "、".join(sorted(unknown)))
    author = _text(item.get("author"), 80, "author")
    text = _text(item.get("text"), 1000, "text", required=True)
    posted_at = _text(item.get("posted_at"), 60, "posted_at")
    url = _link(item.get("url"), "url")
    comment_id = _text(item.get("comment_id"), 128, "comment_id") or _comment_id(url)
    return {
        "author": author, "text": text, "posted_at": posted_at,
        "url": url,
        "draft": _text(item.get("draft"), 800, "draft"),
        "fingerprint": _fingerprint(author, text, posted_at, comment_id),
    }


def normalize_check(item):
    if not isinstance(item, dict):
        raise Invalid("每条核查必须是 JSON 对象")
    unknown = set(item) - CHECK_FIELDS
    if unknown:
        raise Invalid("不支持的字段：" + "、".join(sorted(unknown)))
    url = _link(item.get("url"), "url")
    if not url:
        raise Invalid("url 不能为空：请填你登记的已发布链接")
    status = item.get("status")
    if status not in STATUSES:
        raise Invalid("status 仅支持 ok、partial、unavailable")
    replies = item.get("replies", [])
    if not isinstance(replies, list) or len(replies) > MAX_REPLIES:
        raise Invalid(f"replies 必须是数组，最多 {MAX_REPLIES} 条")
    cleaned = {}
    for number, raw in enumerate(replies, 1):
        try:
            reply = _reply(raw)
        except Invalid as exc:
            raise Invalid(f"第 {number} 条回复：{exc}") from None
        prior = cleaned.get(reply["fingerprint"])
        if prior:
            if prior["text"] == reply["text"]:
                reply["draft"] = reply["draft"] or prior["draft"]
            reply["url"] = reply["url"] or prior["url"]
        cleaned[reply["fingerprint"]] = reply
    return dict(url=url, checked_at=_when(item.get("checked_at")), status=status,
                metrics=json.dumps(_metrics(item.get("metrics")), ensure_ascii=False),
                note=_text(item.get("note"), 500, "note"), replies=list(cleaned.values()))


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


def _save_reply(db, item_id, reply, checked_at):
    key = reply["fingerprint"]
    fallback = _fingerprint(reply["author"], reply["text"], reply["posted_at"])
    # If an older export had no comment id, promote its match in place.
    previous = db.execute("""SELECT * FROM cn_replies WHERE published_id=? AND fingerprint IN (?,?)
                             ORDER BY fingerprint=? DESC LIMIT 1""", (item_id, key, fallback, key)).fetchone()
    if previous is None and key == fallback:
        # A later snapshot may omit the id. Do not downgrade an identified
        # reply or attach a draft to an ambiguous match.
        matches = db.execute("SELECT * FROM cn_replies WHERE published_id=? AND fallback=? LIMIT 2",
                             (item_id, fallback)).fetchall()
        if len(matches) > 1:
            return 0
        if matches:
            previous = matches[0]
            key = previous["fingerprint"]
    if previous is None:
        db.execute("""INSERT INTO cn_replies
            (id,published_id,fingerprint,fallback,author,text,posted_at,url,draft,first_seen,last_seen)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (cn_ids.next_id(db, "cn_replies"), item_id, key, fallback, reply["author"], reply["text"],
             reply["posted_at"], reply["url"], reply["draft"], checked_at, checked_at))
        return 1
    if checked_at >= previous["last_seen"]:
        draft = reply["draft"] or (previous["draft"] if previous["text"] == reply["text"] else "")
        author = reply["author"] or previous["author"]
        posted_at = reply["posted_at"] or previous["posted_at"]
        # An edited comment can appear without its stable id on the next check.
        fallback = _fingerprint(author, reply["text"], posted_at)
        db.execute("""UPDATE cn_replies SET fingerprint=?,fallback=?,author=?,text=?,posted_at=?,url=?,
                      draft=?,last_seen=? WHERE id=?""",
                   (key, fallback, author, reply["text"], posted_at, reply["url"] or previous["url"],
                    draft, checked_at, previous["id"]))
    return 0


def record(root, checks):
    """Replaying a snapshot can enrich a reply without creating new unread events."""
    added = 0
    with database.session(root) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            for check in checks:
                published = db.execute("SELECT id FROM cn_published WHERE url=?", (check["url"],)).fetchone()
                if published is None:
                    raise Invalid("这条内容还没有登记，请先在「国内获客」登记发布链接：" + check["url"])
                item_id = published["id"]
                fields = (item_id, check["checked_at"], check["status"], check["metrics"], check["note"])
                if not db.execute("""SELECT 1 FROM cn_checks WHERE published_id=? AND checked_at=?
                                     AND status=? AND metrics=? AND note=?""", fields).fetchone():
                    db.execute("""INSERT INTO cn_checks(published_id,checked_at,status,metrics,note)
                                  VALUES (?,?,?,?,?)""", fields)
                if check["status"] == "ok":
                    for reply in check["replies"]:
                        added += _save_reply(db, item_id, reply, check["checked_at"])
    return {"checked": len(checks), "added": added}


def _checks(db, item_id):
    rows = db.execute("""SELECT checked_at,status,metrics,note FROM cn_checks
                         WHERE published_id=? ORDER BY checked_at DESC,id DESC LIMIT 20""", (item_id,)).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["metrics"] = json.loads(item["metrics"] or "{}")
        result.append(item)
    return result


def _replies(db, item_id):
    rows = db.execute("""SELECT id,author,text,posted_at,url,draft,unread,replied,first_seen
                         FROM cn_replies WHERE published_id=? ORDER BY id DESC""", (item_id,)).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["unread"] = bool(item["unread"])
        item["replied"] = bool(item["replied"])
        result.append(item)
    return result


def inbox(root):
    """Everything the workbench needs for the domestic follow-up page."""
    with database.session(root) as db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT id,platform,kind,url,title,topic,source_target,day,created_at
                             FROM cn_published ORDER BY id DESC""").fetchall()
        items = []
        unread = 0
        for row in rows:
            item = dict(row)
            item["replies"] = _replies(db, item["id"])
            item["checks"] = _checks(db, item["id"])
            item["unread"] = sum(1 for reply in item["replies"] if reply["unread"])
            unread += item["unread"]
            items.append(item)
    return {"items": items, "unread": unread}


def unread_count(db):
    return db.execute("SELECT count(*) FROM cn_replies WHERE unread=1").fetchone()[0]


def _read_id(value, name):
    if type(value) is not int or not 0 < value < 2**63:
        raise Invalid(f"{name} 必须是正整数")
    return value


def change(root, data):
    """Mark replies read. `{action:'read', id}` / `{action:'read', published_id}` / `{action:'read'}`."""
    if not isinstance(data, dict) or data.get("action") != "read":
        raise Invalid("只支持 read 操作")
    if "id" in data and ("published_id" in data or "through_id" in data):
        raise Invalid("单条标记不能与批量标记一起提交")
    through = _read_id(data["through_id"], "through_id") if "through_id" in data else 2**63 - 1
    unknown = set(data) - {"action", "id", "published_id", "through_id"}
    if unknown:
        raise Invalid("不支持的字段：" + "、".join(sorted(unknown)))
    with database.session(root) as db:
        with db:
            if "id" in data:
                reply_id = _read_id(data["id"], "id")
                changed = db.execute("UPDATE cn_replies SET unread=0 WHERE id=?", (reply_id,)).rowcount
                if not changed:
                    raise LookupError("未找到这条回复")
            elif "published_id" in data:
                item_id = _read_id(data["published_id"], "published_id")
                if not db.execute("SELECT 1 FROM cn_published WHERE id=?", (item_id,)).fetchone():
                    raise LookupError("未找到这条已登记内容")
                db.execute("UPDATE cn_replies SET unread=0 WHERE published_id=? AND id<=?", (item_id, through))
            else:
                db.execute("UPDATE cn_replies SET unread=0 WHERE unread=1 AND id<=?", (through,))
    return inbox(root)
