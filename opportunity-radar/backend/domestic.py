"""DSH-collected domestic public material: validate a hand-off and index it.

DeepSeek Harness opens 小红书, 知乎 and 闲鱼 in the user's own browser session and
writes a JSON file. This module only validates that hand-off and stores links,
short public excerpts and coarse collection metadata for local review. It never
opens pages, takes screenshots, posts content or sends messages.
"""
from contextlib import nullcontext
from datetime import date, datetime
import json
import re
import sys
from urllib.parse import parse_qs, urlsplit

from .common import TZ, check_url, stamp

PLATFORMS = {
    "小红书": {"kind": "平台讨论", "hosts": ("xiaohongshu.com", "rednote.com")},
    "知乎": {"kind": "平台讨论", "hosts": ("zhihu.com",)},
    "闲鱼": {"kind": "交易信号", "hosts": ("goofish.com",)},
}
FIELDS = frozenset(("platform", "url", "title", "excerpt", "published_at",
                    "query", "metrics", "tags"))
METRICS = {"likes": "赞", "collects": "藏", "comments": "评",
           "views": "浏览", "wants": "想要", "shares": "转"}
MAX_ITEMS = 300
MAX_TITLE = 300
MAX_EXCERPT = 900
MAX_QUERY = 100
MAX_TAGS = 10
MAX_FILE = 2_000_000


class Invalid(ValueError):
    """The DSH hand-off does not match the documented JSON shape."""


def _text(value, limit, name, *, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise Invalid(f"{name} 必须是字符串")
    if (any(ord(ch) < 32 and ch not in "\t\n\r" for ch in value)
            or any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)):
        raise Invalid(f"{name} 含控制字符")
    text = " ".join(value.split())
    if required and not text:
        raise Invalid(f"{name} 不能为空")
    if len(text) > limit:
        raise Invalid(f"{name} 超过 {limit} 字，请先截断")
    return text


def _url(value, platform):
    if (not isinstance(value, str) or len(value) > 2048
            or re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", value)):
        raise Invalid("url 必须是 HTTPS 链接")
    try:
        url = check_url(value.strip())
        urlsplit(url).port  # Raises on an invalid or out-of-range port.
    except ValueError:
        raise Invalid("url 必须是 HTTPS 链接") from None
    host = (urlsplit(url).hostname or "").lower()
    if not any(host == item or host.endswith("." + item) for item in PLATFORMS[platform]["hosts"]):
        raise Invalid(f"url 域名不属于{platform}")
    return url


def _when(value):
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise Invalid("published_at 必须是日期或带时区的 ISO 时间")
    value = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            day = date.fromisoformat(value)
            return stamp(datetime(day.year, day.month, day.day, 12, tzinfo=TZ))
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise Invalid("published_at 必须是 YYYY-MM-DD 或带时区的 ISO 时间") from None
    if when.tzinfo is None:
        raise Invalid("published_at 需要时区，例如 2026-12-24T13:20:00+08:00")
    try:
        when.astimezone(TZ)  # The index also needs to represent the Beijing day.
        return stamp(when)
    except OverflowError:
        raise Invalid("published_at 超出有效日期范围") from None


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


def _tags(value):
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise Invalid("tags 必须是数组")
    result = []
    for raw in value:
        if not isinstance(raw, str):
            raise Invalid("tags 的每一项都必须是字符串")
        tag = _text(raw.lstrip("#"), 30, "标签", required=True)
        if tag not in result:
            result.append(tag)
    if len(result) > MAX_TAGS:
        raise Invalid(f"tags 最多 {MAX_TAGS} 个")
    return result


def _meta(query, metrics, tags):
    parts = []
    if query:
        parts.append("检索：" + query)
    if metrics:
        parts.append(" · ".join(label + " " + str(metrics[key])
                                for key, label in METRICS.items() if key in metrics))
    if tags:
        parts.append("标签：" + " ".join("#" + tag for tag in tags))
    return "采集记录 · " + " · ".join(parts) if parts else ""


def _compose(body, meta):
    if not meta:
        return body
    room = MAX_EXCERPT - len(meta) - 2
    if room < 40:
        raise Invalid("query、metrics、tags 太长，摘录放不下")
    if len(body) > room:
        body = body[:room - 1].rstrip() + "…"
    return body + "\n\n" + meta


def normalize(item):
    """Validate one record from the DSH hand-off and build the stored excerpt."""
    if not isinstance(item, dict):
        raise Invalid("每条记录必须是 JSON 对象")
    unknown = set(item) - FIELDS
    if unknown:
        raise Invalid("不支持的字段：" + "、".join(sorted(unknown)))
    platform = item.get("platform")
    if not isinstance(platform, str) or platform not in PLATFORMS:
        raise Invalid("platform 仅支持 小红书、知乎、闲鱼")
    title = _text(item.get("title"), MAX_TITLE, "title", required=True)
    body = _text(item.get("excerpt"), MAX_EXCERPT, "excerpt", required=True)
    query = _text(item.get("query"), MAX_QUERY, "query")
    metrics = _metrics(item.get("metrics"))
    tags = _tags(item.get("tags"))
    return {
        "platform": platform,
        "url": _url(item.get("url"), platform),
        "title": title,
        "excerpt": _compose(body, _meta(query, metrics, tags)),
        "published": _when(item.get("published_at")),
        "body": body, "query": query, "metrics": metrics, "tags": tags,
    }


def loads(text):
    """Accept a JSON array, a single record, {items:[...]} or JSON Lines."""
    if not isinstance(text, str):
        raise Invalid("文件内容必须是 UTF-8 文本")
    text = text.strip()
    if not text:
        raise Invalid("文件为空")
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        try:
            data = [json.loads(line) for line in text.splitlines() if line.strip()]
        except (ValueError, RecursionError):
            raise Invalid("不是有效的 JSON") from None
    if isinstance(data, dict):
        items = data.get("items") if "items" in data else [data]
        if not isinstance(items, list):
            raise Invalid("items 必须是数组")
    elif isinstance(data, list):
        items = data
    else:
        raise Invalid("顶层必须是数组、单条对象或 {items:[…]}")
    if not 0 < len(items) <= MAX_ITEMS:
        raise Invalid(f"一次文件需要 1–{MAX_ITEMS} 条记录")
    result = []
    for number, item in enumerate(items, 1):
        try:
            result.append(normalize(item))
        except Invalid as exc:
            raise Invalid(f"第 {number} 条：{exc}") from None
    return result


def load(path):
    if path == "-":
        text = sys.stdin.read(MAX_FILE + 1)
    else:
        with open(path, encoding="utf-8") as handle:
            text = handle.read(MAX_FILE + 1)
    if len(text.encode("utf-8")) > MAX_FILE:
        raise Invalid("文件超过 2 MB，请拆成若干小文件")
    return loads(text)


def content_key(platform, url):
    """Only coalesce recognized detail pages. Searches and other URLs stay distinct."""
    parts = urlsplit(url)
    path = parts.path.rstrip("/")
    if platform == "小红书":
        note = re.fullmatch(r"/(?:explore|search_result|discovery/item)/([A-Za-z0-9_-]+)", path)
        if note:
            return "xhs:note:" + note[1]
    if platform == "知乎":
        for pattern, kind in ((r"/(?:question/\d+/)?answer/(\d+)", "answer"),
                              (r"/question/(\d+)", "question"), (r"/p/(\d+)", "article"),
                              (r"/pin/(\d+)", "pin")):
            match = re.fullmatch(pattern, path)
            if match:
                return f"zhihu:{kind}:{match[1]}"
    if platform == "闲鱼" and path == "/item":
        ids = parse_qs(parts.query, keep_blank_values=True).get("id", [])
        if len(ids) == 1 and re.fullmatch(r"[0-9]+", ids[0]):
            return "goofish:item:" + ids[0]
    return "url:" + url


def public_url(url):
    """Only retain known public identifiers on domestic links in the uploadable copy."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    host = parts.hostname or ""
    for platform, spec in PLATFORMS.items():
        if any(host == h or host.endswith("." + h) for h in spec["hosts"]):
            key = content_key(platform, url)
            query = "id=" + key.split(":")[-1] if key.startswith("goofish:item:") else ""
            return parts._replace(query=query, fragment="").geturl()
    return url


def schema(db):
    # leads.url remains the original anchor for old observation IDs and decisions.
    # The openable link can rotate independently of the text under review.
    db.execute("""CREATE TABLE IF NOT EXISTS domestic_sources(
        content_key TEXT PRIMARY KEY, lead_url TEXT UNIQUE NOT NULL,
        url TEXT NOT NULL, body TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS domestic_snapshots(
        id INTEGER PRIMARY KEY, content_key TEXT NOT NULL REFERENCES domestic_sources(content_key),
        seen TEXT NOT NULL, query TEXT NOT NULL, metrics TEXT NOT NULL, tags TEXT NOT NULL)""")
    db.execute("""CREATE INDEX IF NOT EXISTS domestic_samples
                  ON domestic_snapshots(content_key,id DESC)""")
    # Legacy duplicate or invalid leads stay on disk, including all historical reviews.
    db.execute("""CREATE TABLE IF NOT EXISTS domestic_inactive(
        identity TEXT PRIMARY KEY, content_key TEXT, reason TEXT NOT NULL)""")


def _sample(db, key, seen, query, metrics, tags):
    db.execute("""INSERT INTO domestic_snapshots(content_key,seen,query,metrics,tags)
                  VALUES (?,?,?,?,?)""",
               (key, seen, query, json.dumps(metrics), json.dumps(tags, ensure_ascii=False)))


def _legacy(excerpt):
    """Older hand-offs stored metadata only in the last line of the excerpt."""
    body, _, meta = excerpt.partition("\n\n采集记录 · ")
    query, metrics, tags = "", {}, []
    for part in meta.split(" · "):
        if part.startswith("检索："):
            query = part[3:]
        elif part.startswith("标签："):
            tags = [tag.lstrip("#") for tag in part[3:].split(" #")]
        else:
            for key, label in METRICS.items():
                if re.fullmatch(label + r" [0-9]{1,13}", part):
                    metrics[key] = int(part.split()[1])
    return body, query, metrics, tags


def migrate(db):
    """Adopt pre-key rows once, preferring an existing reviewed anchor."""
    old = db.execute("""
        SELECT l.url,l.source,l.excerpt,l.seen,l.published FROM leads l
        LEFT JOIN observations o ON o.identity='lead:' || l.url
        WHERE l.source IN ('小红书','知乎','闲鱼')
        AND NOT EXISTS (SELECT 1 FROM domestic_sources WHERE lead_url=l.url)
        AND NOT EXISTS (SELECT 1 FROM domestic_inactive WHERE identity='lead:' || l.url)
        ORDER BY EXISTS(SELECT 1 FROM observation_reviews WHERE item_id=o.id) DESC,
                 l.seen DESC, l.rowid DESC""").fetchall()
    for row in old:
        url = row["url"]
        try:
            _url(url, row["source"])
        except Invalid:
            db.execute("INSERT OR IGNORE INTO domestic_inactive VALUES (?,NULL,'invalid-url')",
                       ("lead:" + url,))
            continue
        try:
            _when(row["published"])
        except Invalid:
            db.execute("INSERT OR IGNORE INTO domestic_inactive VALUES (?,NULL,'invalid-date')",
                       ("lead:" + url,))
            continue
        key = content_key(row["source"], url)
        body, query, metrics, tags = _legacy(row["excerpt"])
        if db.execute("INSERT OR IGNORE INTO domestic_sources VALUES (?,?,?,?)",
                      (key, url, url, body)).rowcount:
            _sample(db, key, row["seen"], query, metrics, tags)
        else:
            db.execute("INSERT OR IGNORE INTO domestic_inactive VALUES (?,?,'duplicate')",
                       ("lead:" + url, key))


def details(db, key, *, limit=10):
    rows = db.execute("""SELECT seen,query,metrics,tags FROM domestic_snapshots
                         WHERE content_key=? ORDER BY id DESC LIMIT ?""", (key, limit))
    return {"key": key, "snapshots": [
        dict(row, metrics=json.loads(row["metrics"]), tags=json.loads(row["tags"])) for row in rows]}


def ingest(db, records, now):
    """Persist each sampling separately, retaining the original observation anchor."""
    counts = {platform: {"examined": 0, "added": 0} for platform in PLATFORMS}
    now_text = stamp(now)
    # The pipeline opens a transaction that store.sync finishes after validation.
    with nullcontext() if db.in_transaction else db:
        for record in records:
            platform = record["platform"]
            url = _url(record["url"], platform)
            key = content_key(platform, url)
            old = db.execute("""SELECT l.url,l.published FROM domestic_sources s
                                JOIN leads l ON s.lead_url=l.url WHERE s.content_key=?""",
                             (key,)).fetchone()
            published = record["published"] or (old["published"] if old else now_text)
            anchor = old["url"] if old else url
            query, metrics, tags = record.get("query", ""), record.get("metrics", {}), record.get("tags", [])
            body = record.get("body", "")
            if _compose(body, _meta(query, metrics, tags)) != record["excerpt"]:
                body, query, metrics, tags = _legacy(record["excerpt"])
            db.execute("""INSERT INTO leads(url,source,published,title,excerpt,state,discovered,seen)
                          VALUES (?,?,?,?,?,NULL,?,?)
                          ON CONFLICT(url) DO UPDATE SET published=excluded.published,
                          title=excluded.title,excerpt=excluded.excerpt,seen=excluded.seen""",
                       (anchor, platform, published, record["title"], record["excerpt"], now_text, now_text))
            db.execute("""INSERT INTO domestic_sources VALUES (?,?,?,?)
                          ON CONFLICT(content_key) DO UPDATE SET url=excluded.url,body=excluded.body""",
                       (key, anchor, url, body))
            _sample(db, key, now_text, query, metrics, tags)
            counts[platform]["examined"] += 1
            counts[platform]["added"] += 0 if old else 1
        for platform, count in counts.items():
            if not count["examined"]:
                continue
            db.execute("""INSERT INTO runs(started,source,examined,added,ok,detail)
                          VALUES (?,?,?,?,1,?)""",
                       (now_text, platform, count["examined"], count["added"],
                        f"DSH 导入 · {count['examined']} 条"))
    return counts
