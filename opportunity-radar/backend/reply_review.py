"""Daily Reddit review. Only local watch files are written. No accounts or post bodies."""
import argparse
import json
import sys

from . import watches
from .common import ROOT

ERRORS = (OSError, ValueError, TypeError, AttributeError, LookupError, OverflowError, RecursionError)


def _row(thread, day):
    # Never mistake yesterday's check or an unread link for a new reply today.
    last = next((c for c in thread["checks"] if c["day"] == day or c["status"] == "locked"), None)
    status = last["status"] if last else "unchecked"
    pending = [r["url"] for r in thread["replies"] if not r["summary"]]
    return dict(id=thread["id"], kind=thread["kind"], target=thread["comment_url"],
                until=thread["until"], status=status, checked_at=last["checked_at"] if last else "",
                needs_browser=status != "deleted" and (status in ("partial", "unavailable", "unchecked") or bool(pending)),
                pending_summary=pending,
                new=[{k: r[k] for k in ("url", "kind", "posted_at", "summary", "impact", "draft")}
                     for r in thread["replies"] if r["detected"][:10] == day],
                known=[r["url"] for r in thread["replies"]],
                mine=[m["url"] for m in thread["mine"]])


def report(root):
    """Read back the same projection as GET /api/replies. Never mark items read."""
    feed = watches.inbox(root)
    day = feed["today"]
    rows = []
    for t in feed["threads"]:
        if t["paused"]:
            continue
        latest = t["checks"][0] if t["checks"] else {}
        closed_today = latest.get("day") == day and latest.get("status") in ("locked", "deleted")
        locked_pending = (latest.get("status") == "locked" and t["until"] >= day
                          and any(not r["summary"] for r in t["replies"]))
        if t["active"] or closed_today or locked_pending:
            rows.append(_row(t, day))
    return dict(day=day, invalid=feed["invalid"], threads=rows)


def scan(root):
    """Use the regular public check (cooldown, file lock, canonical target) first."""
    errors = []
    for t in watches.inbox(root)["threads"]:
        if not t["active"]:
            continue
        try:
            watches.check(root, t["id"], manual=False)
        except watches.Cooldown:
            # Reuse the recent result, including any pending browser work.
            continue
        except ERRORS:
            errors.append(t["id"])
    result = report(root)
    result["failed_ids"] = errors
    for row in result["threads"]:
        if row["id"] in errors:
            # A previous successful read today cannot vouch for a failed scan.
            row.update(status="unchecked", checked_at="", needs_browser=True)
    return result


def save(root, ident, review):
    """Save only the verified subset of a browser review and confirm durable visibility."""
    thread = next((t for t in watches.inbox(root)["threads"] if t["id"] == ident), None)
    if not thread or review["target"] != thread["comment_url"]:
        raise ValueError("different watch")
    own = {thread["comment_url"], thread["parent_url"], *(m["url"] for m in thread["mine"])}
    replies = review["replies"]
    if not isinstance(replies, list):
        raise ValueError("expected replies")
    expected, parents = set(), {}
    known = {r["url"]: r for r in thread["replies"]}
    for item in replies:
        link = watches.permalink(item["url"], thread["post_url"])
        if link in own or link in expected or not item["summary"].strip():
            raise ValueError("expected a distinct external reply with a summary")
        parent = item.get("parent_url")
        if item["kind"] == "direct":
            if thread["kind"] == "post" and parent:
                raise ValueError("top-level post reply expected")
            if thread["kind"] == "comment" and watches.permalink(parent) != thread["comment_url"]:
                raise ValueError("wrong comment branch")
        elif item["kind"] == "nested" and parent:
            parent = watches.permalink(parent, thread["post_url"])
            if parent == thread["comment_url"]:
                raise ValueError("direct reply marked as nested")
            parents[link] = parent
        else:
            raise ValueError("missing or invalid parent")
        expected.add(link)

    # A nested reply may appear before its parent. Trace each chain once.
    # A post covers all branches, including replies to unregistered OP comments.
    anchors = (set(known) - expected) | (expected - parents.keys()) | {m["url"] for m in thread["mine"]}
    for link in parents:
        path = set()
        while link not in anchors:
            if link in path:
                raise ValueError("cyclic parent chain")
            path.add(link)
            parent = parents[link]
            if parent not in parents:
                if (thread["kind"] == "comment" and parent not in anchors
                        and known.get(link, {}).get("parent_url") != parent):
                    raise ValueError("unverified comment branch")
                break
            link = parent
        anchors.update(path)

    # For a post the counter includes the submitter and replies already seen.
    # Count all verified nodes, not just this run's new external comments.
    if review["status"] == "ok" and thread["kind"] == "post":
        total, visible = review.get("total"), review.get("visible")
        if (type(total) is not int or type(visible) is not int or total != visible
                or visible < len(expected | set(known) | set(parents.values()))):
            review = dict(review, status="partial")
    added = watches.record(root, ident, review)
    result = report(root)
    row = next((r for r in result["threads"] if r["id"] == ident), None)
    if not row or not expected <= set(row["known"]) - set(row["pending_summary"]):
        raise ValueError("incomplete readback")
    return dict(id=ident, added=added, status=row["status"], checked_at=row["checked_at"],
                verified=sorted(expected), pending_summary=row["pending_summary"])


def main():
    parser = argparse.ArgumentParser(description="本机讨论跟进，每日匿名检查、浏览器补核和回读")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("scan", help="检查活跃讨论，保存匿名接口结果，列出需浏览器复核的讨论")
    commands.add_parser("save", help="从标准输入读取一份浏览器核查 JSON，合并并回读").add_argument("id")
    commands.add_parser("report", help="只读今日记录，包括新回复、无法核实和待补摘要的讨论")
    args = parser.parse_args()
    try:
        if args.action == "save":
            result = save(ROOT, args.id, json.load(sys.stdin))
        elif args.action == "scan":
            result = scan(ROOT)
        else:
            result = report(ROOT)
    except ERRORS:
        parser.error("核查未完成，请回读本机记录，核对目标链接、回复关系、跟踪期限和文件权限")
    print(json.dumps(result, ensure_ascii=False))
    if result.get("invalid") or result.get("failed_ids"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
