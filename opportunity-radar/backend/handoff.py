"""Local handoff from a reviewed Reddit target to a user's confirmed, published comment."""
from datetime import datetime, timedelta
import json
import re
import sys

from . import watches
from .reddit_links import target_links
from .common import ROOT, TZ, write
from .store.categories import DOMAINS

FILE = "data/outreach-picks.json"


def _pick(item, now):
    if not isinstance(item, dict) or set(item) - {"domain"} != {"target", "topic", "context", "draft", "checked_at"}:
        raise ValueError("incomplete handoff")
    domain = item.get("domain", "视频与剪辑")
    if domain not in DOMAINS:
        raise ValueError("unknown domain")
    post, target = target_links(item["target"])
    checked = datetime.fromisoformat(item["checked_at"])
    if not checked.tzinfo or checked > now:
        raise ValueError("missing or future timestamp")
    draft = watches._text(item["draft"], 1200, required=True)
    context = watches._text(item["context"], 250, required=True)
    topic = watches._text(item["topic"], 120, required=True)
    if (not re.search(r"[a-zA-Z]", draft) or
            re.search(r"@|https?://|www\.|[/\\](?:users|home|private)[/\\]|(?:\d[ -]?){10,}|(?:sk-|ghp_|github_pat_)\w{6,}",
                      " ".join((topic, context, draft)), re.I)):
        raise ValueError("unsafe draft")
    return dict(post=post, target=target, topic=topic, context=context, domain=domain,
                draft=draft, checked_at=checked.astimezone(TZ).isoformat(timespec="seconds"))


def _picks(items, now):
    if not isinstance(items, list) or len(items) > 3:
        raise ValueError("at most three reviewed discussions")
    rows = [_pick(row, now) for row in items]
    if len(set(x["post"] for x in rows)) != len(rows):
        raise ValueError("duplicate post")
    return [r for r in rows if now - datetime.fromisoformat(r["checked_at"]) < timedelta(days=1)]


def prepare(root, items):
    rows = _picks(items, datetime.now(TZ))
    if len(items) != len(rows):
        raise ValueError("old picks")
    # Keep only canonical URLs and validated fields, not the original share metadata.
    for row in rows:
        del row["post"]
    write(root / FILE, json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    return len(rows)


def feed(root):
    # Never return the user's comments, notes or identifiers to the public dashboard.
    result = watches.inbox(root)
    tracked = [dict(id=t["id"], kind=t["kind"], post=t["post_url"], target=t["parent_url"],
                    answered=bool(t["replies"])) for t in result["threads"]]
    existing = {t["post"] for t in tracked}
    path = root / FILE
    picks = []
    if path.is_file():
        if path.is_symlink():
            raise ValueError("private file required")
        picks = _picks(json.loads(path.read_text(encoding="utf8")), datetime.now(TZ))
    return dict(tracked=tracked, invalid=result["invalid"],
                picks=[] if result["invalid"] else [r for r in picks if r["post"] not in existing])


def register(root, item):
    """Input has been verified by the human or Codex. Do not resolve untrusted URLs here."""
    if not isinstance(item, dict) or set(item) - {"domain"} != {"url", "target", "topic", "day"}:
        raise ValueError("confirmed target and own permalink required")
    post, target = target_links(item["target"])
    url = watches.permalink(item["url"], post)
    if target == url:
        raise ValueError("cannot reply to self")
    inbox = watches.inbox(root)
    if inbox["invalid"]:
        raise ValueError("incomplete tracking history")
    threads = inbox["threads"]
    for thread in threads:
        if url in {thread["comment_url"], *(m["url"] for m in thread["mine"])}:
            return thread["id"]
    for thread in threads:
        if (thread["kind"] == "post" and thread["post_url"] == post
                or target in {r["url"] for r in thread["replies"]}):
            watches.change(root, dict(action="continue", id=thread["id"], day=item["day"],
                                      url=url, note=item["topic"]))
            return thread["id"]
    until = datetime.now(TZ).date() + timedelta(days=7)
    domain = item.get("domain")
    if "domain" not in item:
        domain = next((p["domain"] for p in feed(root)["picks"] if p["post"] == post), "未分类")
    data = watches.change(root, dict(action="add", url=url, topic=item["topic"], day=item["day"],
                                     domain=domain, until=until.isoformat()), parent_url=target if post != target else "")
    return next(t["id"] for t in data["threads"] if t["comment_url"] == url)


def main():
    try:
        if sys.argv[1:] == ["register"]:
            ident = register(ROOT, json.load(sys.stdin))
            thread = next((t for t in watches.inbox(ROOT)["threads"] if t["id"] == ident), None)
            print("已登记，跟踪编号", ident)
            if not thread or not thread["active"]:
                print("当前未纳入每日核查。请到讨论跟进查看状态，按需调整期限或恢复跟踪。")
        elif sys.argv[1:] == ["prepare"]:
            print("已更新本机待回复清单", prepare(ROOT, json.load(sys.stdin)))
        else:
            raise ValueError("command required")
    except (LookupError, TypeError, ValueError, OSError, AttributeError, OverflowError, RecursionError):
        sys.exit("请检查 prepare 或 register 的输入、评论归属、日期和本机记录。")


if __name__ == "__main__":
    main()
