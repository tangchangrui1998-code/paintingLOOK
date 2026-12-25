"""国内（知乎 / 小红书）获客：DSH 核实的回帖目标，以及用户自己登记的已发布内容。

DSH reads the original post and writes a target-specific Chinese draft. The user
still opens the page, edits, publishes, and registers the permanent link here.
This module never opens a platform, sends a reply, or takes a draft as published.
"""
from datetime import date, datetime
import json
import re
import sys
from urllib.parse import urlsplit

from . import cn_ids, database
from .common import TZ, UTC, check_url, stamp, write
from .store.categories import DOMAINS

FILE = "data/cn-outreach-picks.json"
PLATFORMS = {
    "知乎": ("zhihu.com", "www.zhihu.com", "zhuanlan.zhihu.com"),
    "小红书": ("xiaohongshu.com", "www.xiaohongshu.com", "www.rednote.com", "rednote.com"),
}
KINDS = {"知乎": ("文章", "回答", "评论"), "小红书": ("笔记", "评论")}
TARGET_FIELDS = frozenset(("platform", "target", "post", "topic", "context",
                           "draft", "checked_at", "domain"))
REGISTER_FIELDS = frozenset(("action", "platform", "kind", "url", "title", "topic",
                             "source_target", "day", "create_only"))
MAX_TARGETS = 20


class Invalid(ValueError):
    """The DSH target hand-off or a registration does not match the documented shape."""


def _text(value, limit, name, *, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise Invalid(f"{name} 必须是字符串")
    if any(ord(ch) < 32 and ch not in "\t\n\r" for ch in value):
        raise Invalid(f"{name} 含控制字符")
    text = value.strip()
    if required and not text:
        raise Invalid(f"{name} 不能为空")
    if len(text) > limit:
        raise Invalid(f"{name} 超过 {limit} 字")
    return text


def _link(value, platform):
    if not isinstance(value, str) or len(value) > 2048:
        raise Invalid("链接必须是 HTTPS 原文地址")
    try:
        url = check_url(value.strip())
    except ValueError:
        raise Invalid("链接必须是 HTTPS 原文地址") from None
    host = (urlsplit(url).hostname or "").lower()
    if not any(host == item or host.endswith("." + item) for item in PLATFORMS[platform]):
        raise Invalid(f"链接域名不属于{platform}")
    return url


def _when(value, name="checked_at"):
    if not isinstance(value, str):
        raise Invalid(f"{name} 必须是带时区的 ISO 时间")
    try:
        when = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise Invalid(f"{name} 必须是带时区的 ISO 时间") from None
    if when.tzinfo is None:
        raise Invalid(f"{name} 需要时区，例如 2026-12-24T13:20:00+08:00")
    return when.astimezone(TZ).isoformat(timespec="seconds")


def _day(value):
    if value is None or value == "":
        return datetime.now(TZ).date().isoformat()
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        raise Invalid("day 必须是 YYYY-MM-DD（北京时间）")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise Invalid("day 必须是有效日期") from None


def _target(item, now):
    if not isinstance(item, dict):
        raise Invalid("每条回帖目标必须是 JSON 对象")
    unknown = set(item) - TARGET_FIELDS
    if unknown:
        raise Invalid("不支持的字段：" + "、".join(sorted(unknown)))
    platform = item.get("platform")
    if not isinstance(platform, str) or platform not in PLATFORMS:
        raise Invalid("platform 仅支持 知乎、小红书")
    target = _link(item.get("target"), platform)
    post = _link(item.get("post"), platform) if item.get("post") else ""
    domain = item.get("domain") or "视频与剪辑"
    if not isinstance(domain, str) or domain not in DOMAINS:
        raise Invalid("未知的领域")
    checked = _when(item.get("checked_at"))
    if datetime.fromisoformat(checked) > now:
        raise Invalid("checked_at 不能晚于现在")
    return dict(platform=platform, target=target, post=post,
                topic=_text(item.get("topic"), 120, "topic", required=True),
                context=_text(item.get("context"), 300, "context", required=True),
                draft=_text(item.get("draft"), 800, "draft", required=True),
                checked_at=checked, domain=domain)


def _items(data):
    if isinstance(data, dict):
        data = data.get("items") if "items" in data else [data]
    if not isinstance(data, list) or not 0 < len(data) <= MAX_TARGETS:
        raise Invalid(f"需要 1–{MAX_TARGETS} 条回帖目标")
    return data


def normalize_targets(data, now=None):
    now = now or datetime.now(TZ)
    result = []
    seen = set()
    for number, item in enumerate(_items(data), 1):
        try:
            target = _target(item, now)
            if target["target"] in seen:
                raise Invalid("回帖目标重复，请使用具体评论链接")
            seen.add(target["target"])
            result.append(target)
        except Invalid as exc:
            raise Invalid(f"第 {number} 条：{exc}") from None
    return result


def loads(text, now=None):
    if not isinstance(text, str) or not text.strip():
        raise Invalid("文件为空")
    try:
        data = json.loads(text)
    except ValueError:
        try:
            data = [json.loads(line) for line in text.splitlines() if line.strip()]
        except ValueError:
            raise Invalid("不是有效的 JSON") from None
    return normalize_targets(data, now=now)


def load_file(path, now=None):
    if path == "-":
        text = sys.stdin.read(2_000_001)
    else:
        with open(path, encoding="utf-8") as handle:
            text = handle.read(2_000_001)
    if len(text) > 2_000_000:
        raise Invalid("文件超过 2 MB")
    return loads(text, now=now)


def write_targets(root, targets):
    write(root / FILE, json.dumps(targets, ensure_ascii=False, indent=2) + "\n")


def targets_file(root):
    path = root / FILE
    if not path.is_file():
        return []
    if path.is_symlink():
        raise Invalid("回帖目标清单不能是符号链接")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Invalid("回帖目标清单无效，请让 DSH 重新导入") from None
    return normalize_targets(data)


def _published(db):
    return [dict(row) for row in db.execute("""
        SELECT id,platform,kind,url,title,topic,source_target,day,created_at
        FROM cn_published ORDER BY id DESC
    """)]


def _feed(db, targets):
    published = _published(db)
    used = {row["source_target"] for row in published if row["source_target"]}
    for target in targets:
        target["replied"] = target["target"] in used
    return {"targets": targets, "published": published}


def feed(root):
    """Targets decorated with whether their exact target URL was registered, plus own posts."""
    with database.session(root) as db:
        return _feed(db, targets_file(root))


def register(root, data):
    if not isinstance(data, dict) or set(data) - REGISTER_FIELDS or data.get("action") != "register":
        raise Invalid("请提交 register 操作及正确的字段")
    platform = data.get("platform")
    if not isinstance(platform, str) or platform not in PLATFORMS:
        raise Invalid("platform 仅支持 知乎、小红书")
    kind = data.get("kind")
    if kind not in KINDS[platform]:
        raise Invalid(f"{platform}只支持：" + "、".join(KINDS[platform]))
    url = _link(data.get("url"), platform)
    source_target = _link(data.get("source_target"), platform) if data.get("source_target") else ""
    title = _text(data.get("title"), 300, "title", required=True)
    topic = _text(data.get("topic"), 200, "topic")
    day = _day(data.get("day"))
    if type(data.get("create_only", False)) is not bool:
        raise Invalid("create_only 必须是布尔值")
    targets = targets_file(root)
    now = stamp(datetime.now(UTC))
    with database.session(root) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id,kind,source_target FROM cn_published WHERE url=?", (url,)).fetchone()
            if row:
                if data.get("create_only"):
                    raise Invalid("链接已经登记，请先刷新并核对原记录")
                if row["source_target"] != source_target or row["kind"] != kind:
                    raise Invalid("此链接已登记给其他类型或目标，请检查永久链接")
                db.execute("""UPDATE cn_published SET platform=?,kind=?,title=?,topic=?,
                              source_target=?,day=? WHERE id=?""",
                           (platform, kind, title, topic or title, source_target, day, row["id"]))
                item_id = row["id"]
            else:
                item_id = cn_ids.next_id(db, "cn_published")
                db.execute("""INSERT INTO cn_published
                    (id,url,platform,kind,title,topic,source_target,day,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                    (item_id, url, platform, kind, title, topic or title, source_target, day, now))
            return {"id": item_id, **_feed(db, targets)}


def remove(root, data):
    if (not isinstance(data, dict) or set(data) != {"action", "id"}
            or data.get("action") != "delete" or type(data.get("id")) is not int
            or not 0 < data["id"] < 2**63):
        raise Invalid("请提交 delete 操作及记录编号")
    targets = targets_file(root)
    with database.session(root) as db:
        with db:
            changed = db.execute("DELETE FROM cn_published WHERE id=?", (data["id"],)).rowcount
            if not changed:
                raise LookupError("未找到这条记录")
            return _feed(db, targets)


def change(root, data):
    if not isinstance(data, dict):
        raise Invalid("请求格式无效")
    if data.get("action") == "register":
        return register(root, data)
    if data.get("action") == "delete":
        return remove(root, data)
    raise Invalid("不支持的操作")
