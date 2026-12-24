"""DSH-collected domestic public material: validate a hand-off and index it.

DeepSeek Harness opens 小红书, 知乎 and 闲鱼 in the user's own browser session and
writes a JSON file. This module only validates that hand-off and stores links,
short public excerpts and coarse collection metadata for local review. It never
opens pages, takes screenshots, posts content or sends messages.
"""
from datetime import date, datetime
import json
import re
import sys
from urllib.parse import urlsplit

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
    if not isinstance(value, str) or len(value) > 2048:
        raise Invalid("url 必须是 HTTPS 链接")
    try:
        url = check_url(value.strip())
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
    return stamp(when)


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
        tag = " ".join(raw.lstrip("#").split())
        if not tag:
            raise Invalid("tags 不能为空")
        if len(tag) > 30:
            raise Invalid("单个标签不能超过 30 字")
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
    if platform not in PLATFORMS:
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
    except ValueError:
        try:
            data = [json.loads(line) for line in text.splitlines() if line.strip()]
        except ValueError:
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
    if len(text) > MAX_FILE:
        raise Invalid("文件超过 2 MB，请拆成若干小文件")
    return loads(text)


def ingest(db, records, now):
    """Write normalized records into leads with one collector-style receipt per platform.

    URL remains the identity: re-importing the same link updates its text without
    creating another observation. A changed public text becomes a new revision in
    the next store.sync, exactly like a collector's revised title or excerpt.
    """
    counts = {platform: {"examined": 0, "added": 0} for platform in PLATFORMS}
    now_text = stamp(now)
    with db:
        for record in records:
            platform = record["platform"]
            url = record["url"]
            old = db.execute("SELECT published FROM leads WHERE url=?", (url,)).fetchone()
            published = record["published"] or (old["published"] if old else now_text)
            if old:
                db.execute("UPDATE leads SET source=?,published=?,title=?,excerpt=?,seen=? WHERE url=?",
                           (platform, published, record["title"], record["excerpt"], now_text, url))
            else:
                db.execute("""INSERT INTO leads(url,source,published,title,excerpt,state,discovered,seen)
                              VALUES (?,?,?,?,?,NULL,?,?)""",
                           (url, platform, published, record["title"], record["excerpt"], now_text, now_text))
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
