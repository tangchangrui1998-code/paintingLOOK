"""Private Reddit discussion log. Never part of report rendering, model input or exports."""
import argparse
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import threading

from .common import ROOT, TZ, write
from .collectors import reddit_replies
from .store.categories import DOMAINS
from .reddit_links import comment_links, postlink

NAME = re.compile(r"reelpreflight-watch-([0-9]{3,9})\.json")
STATES = ("ok", "partial", "unavailable", "locked", "deleted")
CHECK_LOCK = threading.Lock()
MAX_SIZE = 2_000_000


class Duplicate(ValueError):
    pass


class Cooldown(ValueError):
    pass


def _text(value, limit=500, *, required=False):
    if (not isinstance(value, str) or len(value) > limit or (required and not value.strip())
            or re.search(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]", value)):
        raise ValueError("invalid text")
    return value.strip()


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        raise ValueError("invalid day")
    return date.fromisoformat(value)


def _time(value):
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not when.tzinfo:
        raise ValueError("timezone required")
    return when.astimezone(TZ).isoformat(timespec="seconds")


def _draft_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", value):
        raise ValueError("invalid draft id")
    return value


def permalink(value, post=None):
    """A comment is always required for an existing comment watch or continuation."""
    base, url = comment_links(value)
    if post and base != post:
        raise ValueError("different post")
    return url


def _rows(values):
    if not isinstance(values, list):
        raise ValueError("array required")
    return values


def _reply(item, post, own):
    url = permalink(item["url"], post)
    kind = item.get("kind", "unknown")
    if kind not in ("direct", "nested", "unknown"):
        raise ValueError("unexpected relationship")
    parent = permalink(item["parent_url"], post) if item.get("parent_url") else ""
    if kind == "direct" and parent and parent not in own:
        raise ValueError("unrelated parent")
    return dict(url=url, kind=kind, parent_url=parent,
                posted_at=_time(item["posted_at"]) if item.get("posted_at") else "",
                summary=_text(item.get("summary", "")), draft=_text(item.get("draft", ""), 1200),
                impact=_text(item.get("impact", "")))


def _source(value):
    return "manual" if value == "manual" else "review"


def _project(data, today):
    """Allowlist every returned field. A collector seeing a reply does not mark it read."""
    # Existing tracking files predate cross-domain support and belong to ReelPreflight.
    domain = data.get("domain", "视频与剪辑")
    if domain not in DOMAINS:
        raise ValueError("unknown domain")
    # comment_url is also the root link used by older daily-check clients.
    kind = data.get("kind", "comment")
    if kind == "post" and not data.get("parent_url"):
        post = url = postlink(data["comment_url"])
        parent = ""
    elif kind == "comment":
        post, url = comment_links(data["comment_url"])
        parent = permalink(data["parent_url"], post) if data.get("parent_url") else ""
    else:
        raise ValueError("invalid watch root")
    day = _date(data["posted_day_bjt"])
    until = _date(data["until"]) if "until" in data else day + timedelta(days=7)
    mine = [dict(url=permalink(x["url"], post), day=_date(x["day"]).isoformat(),
                 note=_text(x.get("note", ""), 300)) for x in _rows(data.get("mine", []))]
    own = {url, *(x["url"] for x in mine)}
    checks, found = [], {}

    def include(reply, detected, source="review"):
        link = reply["url"]
        if link in own or link == parent:
            return
        if link not in found:
            key = hashlib.sha256(link.encode()).hexdigest()[:32]
            found[link] = dict(reply, key=key, detected=detected, source=source)
        else:
            old = found[link]
            if reply["summary"]:
                old["source"] = source
            old.update({k: v for k, v in reply.items() if v and (k != "kind" or v != "unknown")})
            if detected and not old["detected"]:
                old["detected"] = detected

    for check in _rows(data.get("checks", [])):
        checked = _time(check["checked_at"]) if check.get("checked_at") else ""
        when = _date(check.get("day") or check.get("date") or checked[:10]).isoformat()
        status = check.get("status", "unavailable")
        if status not in STATES:
            status = "unavailable"
        source = _source(check.get("source"))
        entry = dict(day=when, checked_at=checked, status=status, source=source,
                     summary=_text(check.get("summary", "")))
        if entry["summary"]:
            entry.update(summary_at=_time(check["summary_at"]) if check.get("summary_at") else checked,
                         summary_source=_source(check.get("summary_source", source)))
        checks.append(entry)
        for item in _rows(check.get("replies", [])):
            detected = _time(item["detected"]) if item.get("detected") else checked or when
            include(_reply(item, post, own), detected, _source(item.get("source", source)))
        for link in _rows(check.get("reply_urls", [])):
            include(_reply({"url": link}, post, own), checked or when, source)
    for link in _rows(data.get("seen_reply_urls", [])):
        include(_reply({"url": link}, post, own), "")
    checks.sort(key=lambda c: c["checked_at"] or c["day"], reverse=True)
    read = set(_rows(data.get("read_keys", [])))
    replies = sorted(found.values(), key=lambda r: r["posted_at"] or r["detected"], reverse=True)
    for item in replies:
        item["unread"] = item["key"] not in read
    paused = data.get("paused", False)
    if type(paused) is not bool:
        raise ValueError("invalid pause")
    finished = bool(checks and checks[0]["status"] in ("locked", "deleted"))
    return dict(id=data["id"], kind=kind, domain=domain, topic=_text(data["topic"], 120, required=True),
                draft_id=_draft_id(data["draft_id"]) if kind == "post" and "draft_id" in data else "",
                comment_url=url, post_url=post, parent_url=parent,
                verified_at=_time(data["verified_at"]) if data.get("verified_at") else "",
                visibility=_text(data.get("visibility", "")), baseline=_text(data.get("baseline", "")),
                posted_day_bjt=day.isoformat(), until=until.isoformat(), paused=paused,
                active=not (paused or finished) and day <= today <= until,
                mine=mine, checks=checks, replies=replies)


def _load(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError("file required")
        raw = f.read(MAX_SIZE + 1)
    if len(raw) > MAX_SIZE:
        raise ValueError("too large")
    record = json.loads(raw)
    if record["id"] != NAME.fullmatch(path.name)[1]:
        raise ValueError("mismatched record")
    return record


def inbox(root, summary=False):
    today = datetime.now(TZ).date()
    threads = []
    invalid = 0
    for path in sorted((root / "data").glob("reelpreflight-watch-*.json")):
        if not NAME.fullmatch(path.name):
            continue
        try:
            threads.append(_project(_load(path), today))
        except (ValueError, AttributeError, LookupError, OSError, OverflowError, RecursionError, TypeError):
            invalid += 1
    keys = sorted({r["key"] for t in threads for r in t["replies"] if r["unread"]})
    result = dict(unread_keys=keys, invalid=invalid)
    if not summary:
        result.update(today=today.isoformat(), threads=threads)
    return result


@contextmanager
def _writer(root):
    folder = root / "data"
    folder.mkdir(exist_ok=True)
    with os.fdopen(os.open(folder / ".watches.lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600), "wb") as fp:
        fcntl.flock(fp, fcntl.LOCK_EX)
        yield


def _get(root, ident):
    if not isinstance(ident, str) or not re.fullmatch(r"[0-9]{3,9}", ident):
        raise ValueError("invalid id")
    path = root / "data" / f"reelpreflight-watch-{ident}.json"
    try:
        return path, _load(path)
    except FileNotFoundError:
        raise LookupError("unknown discussion") from None


def _save(path, data):
    _project(data, datetime.now(TZ).date())
    raw = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if len(raw.encode()) > MAX_SIZE:
        raise ValueError("too large")
    write(path, raw)


def _unique_url(root, url, *, new_root=False, draft_id=None):
    for item in inbox(root)["threads"]:
        if draft_id and item["draft_id"] == draft_id:
            raise Duplicate("draft already tracked")
        if url == item["comment_url"] or any(x["url"] == url for x in item["mine"]):
            raise Duplicate("already tracked")
        # A whole-post watch covers every branch. Multiple comment-only roots are still fine.
        if new_root and (url == item["post_url"] or
                         (item["kind"] == "post" and url.startswith(item["post_url"]))):
            raise Duplicate("overlapping post and comment watches")


def record(root, ident, report, *, manual=False):
    """Merge a verified check under the same lock as UI changes, even across processes."""
    status = report["status"]
    if status not in STATES or not isinstance(report.get("replies"), list):
        raise ValueError("bad report")
    now = datetime.now(TZ)
    day = now.date().isoformat()
    with _writer(root):
        path, data = _get(root, ident)
        before = _project(data, now.date())
        own = {before["comment_url"], *(m["url"] for m in before["mine"])}
        incoming = [_reply(x, before["post_url"], own) for x in report["replies"]]
        known = {r["url"]: r for r in before["replies"]}
        if not before["active"]:
            # A scan may find the last replies at the same time it learns the
            # thread is locked. Allow their review without reopening the watch.
            if (manual or before["paused"] or not before["posted_day_bjt"] <= day <= before["until"]
                    or not before["checks"] or before["checks"][0]["status"] != "locked"
                    or status not in ("ok", "partial", "locked")
                    or not incoming or any(row["url"] not in known for row in incoming)):
                raise ValueError("tracking inactive")
            status = "locked"
        if status == "unavailable" and incoming:
            raise ValueError("unverified results")
        checks = data.setdefault("checks", [])
        current = next((c for c in checks if c.get("day", c.get("date")) == day), None)
        if current is None:
            current = {"day": day, "replies": []}
            checks.append(current)
        checked = now.isoformat(timespec="seconds")
        source = "manual" if manual else "review"
        # Older records used the last check's time and source for every reply.
        # Preserve those defaults before replacing the day's latest attempt.
        prior = current.get("checked_at") or checked
        origin = _source(current.get("source"))
        rows = {permalink(row["url"]): row for row in current.get("replies", [])}
        for row in rows.values():
            row.setdefault("detected", prior)
            row.setdefault("source", origin)
        summary = _text(report.get("summary", ""))
        if summary and (status != "unavailable" or not current.get("summary")):
            current.update(summary=summary, summary_at=checked, summary_source=source)
        elif current.get("summary"):
            current.setdefault("summary_at", prior)
            current.setdefault("summary_source", origin)
        current.update(status=status, checked_at=checked, source=source)

        # Write only newly verified fields. The same permalink can be returned
        # by the API, browser and daily review in any order, even across days.
        for row in incoming:
            url = row["url"]
            if url in own or url == before["parent_url"]:
                continue
            old = known.setdefault(url, {})
            extra = {k: v for k, v in row.items() if v and not old.get(k)}
            if old.get("kind") == "unknown" and row["kind"] != "unknown":
                extra["kind"] = row["kind"]
            if not extra:
                continue
            saved = rows.setdefault(url, dict(url=url, detected=checked, source=source))
            saved.update(extra)
            if "summary" in extra:
                saved["source"] = source
            old.update(extra)
        current["replies"] = list(rows.values())
        after = _project(data, now.date())
        data["seen_reply_urls"] = [r["url"] for r in after["replies"]]
        _save(path, data)
        return len(after["replies"]) - len(before["replies"])


def check(root, ident, *, manual=True):
    """Run a single metadata lookup for a manual or scheduled check."""
    if not CHECK_LOCK.acquire(False):
        raise BlockingIOError()
    try:
        _, data = _get(root, ident)
        now = datetime.now(TZ)
        obj = _project(data, now.date())
        if not obj["active"]:
            raise ValueError("not active")
        last = obj["checks"][0] if obj["checks"] else None
        if last and last["checked_at"] and (now - datetime.fromisoformat(last["checked_at"])).total_seconds() < 60:
            raise Cooldown("too soon")
        # Only the stored, normalized permalink can be checked. Do not hold the file lock here.
        report = reddit_replies.fetch_replies(obj["comment_url"])
        record(root, ident, report, manual=manual)
    finally:
        CHECK_LOCK.release()


def change(root, payload, *, parent_url=""):
    op = payload.get("action")
    add = {"topic", "day", "url", "until"}
    fields = {"add": add, "add_post": add | {"domain"},
              "link_post": {"id", "url", "domain", "draft_id"},
              "continue": {"id", "day", "url", "note"},
              "pause": {"id", "paused"}, "extend": {"id", "until"},
              "read": {"id", "keys"}, "check": {"id"}}
    if op == "add" and "domain" in payload:
        fields["add"].add("domain")
    if op == "add_post" and "draft_id" in payload:
        fields["add_post"].add("draft_id")
    if op == "continue" and "until" in payload:
        fields["continue"].add("until")
    if not isinstance(op, str) or op not in fields or set(payload) != fields[op] | {"action"}:
        raise ValueError("unknown command")
    if "domain" in payload and payload["domain"] not in DOMAINS:
        raise ValueError("unknown domain")
    ident = payload.get("id")
    draft_id = _draft_id(payload["draft_id"]) if "draft_id" in payload else None
    if op == "check":
        check(root, ident)
    else:
        today = datetime.now(TZ).date()
        with _writer(root):
            if op in ("add", "add_post"):
                if op == "add_post":
                    if parent_url:
                        raise ValueError("a post cannot have a parent")
                    url = postlink(payload["url"])
                else:
                    post, url = comment_links(payload["url"])
                _unique_url(root, url, new_root=True, draft_id=draft_id)
                first = _date(payload["day"])
                if first > today or _date(payload["until"]) < today:
                    raise ValueError("invalid dates")
                numbers = [int(m[1]) for p in (root / "data").iterdir() if (m := NAME.fullmatch(p.name))]
                ident = str(max(numbers, default=0) + 1).zfill(3)
                path = root / "data" / f"reelpreflight-watch-{ident}.json"
                data = dict(id=ident, domain=payload.get("domain", "未分类"), topic=_text(payload["topic"], 120, required=True),
                            comment_url=url, posted_day_bjt=first.isoformat(), until=payload["until"],
                            checks=[], seen_reply_urls=[])
                if op == "add_post":
                    data["kind"] = "post"
                    # Save the association in the same atomic file as the new watch.
                    # A failed notebook save can then be repaired without reposting.
                    if draft_id:
                        data["draft_id"] = draft_id
                elif parent_url:
                    data["parent_url"] = permalink(parent_url, post)
            else:
                path, data = _get(root, ident)
                obj = _project(data, today)
                if op == "link_post":
                    if (obj["kind"] != "post" or obj["post_url"] != postlink(payload["url"])
                            or obj["domain"] != payload["domain"]):
                        raise ValueError("post mismatch")
                    if (obj["draft_id"] and obj["draft_id"] != draft_id or
                            any(t["id"] != ident and t["draft_id"] == draft_id for t in inbox(root)["threads"])):
                        raise Duplicate("post or draft already linked")
                    data["draft_id"] = draft_id
                elif op == "pause":
                    if type(payload["paused"]) is not bool:
                        raise ValueError("expected bool")
                    data["paused"] = payload["paused"]
                elif op == "extend":
                    if _date(payload["until"]) < today:
                        raise ValueError("invalid until")
                    data.update(until=payload["until"], paused=False)
                elif op == "continue":
                    url = permalink(payload["url"], obj["post_url"])
                    _unique_url(root, url)
                    if (not obj["posted_day_bjt"] <= payload["day"] <= today.isoformat()
                            or url == obj["parent_url"] or any(x["url"] == url for x in obj["replies"])):
                        raise ValueError("invalid continuation")
                    if "until" in payload:
                        # Only an explicit opt-in can renew an expired, open discussion.
                        # Recheck under the lock in case another window paused it.
                        if (obj["paused"] or _date(obj["until"]) >= today or _date(payload["until"]) < today
                                or (obj["checks"] and obj["checks"][0]["status"] in ("locked", "deleted"))):
                            raise ValueError("cannot renew discussion")
                        data["until"] = payload["until"]
                    data.setdefault("mine", []).append(dict(url=url, day=_date(payload["day"]).isoformat(),
                                                            note=_text(payload["note"], 300)))
                elif op == "read":
                    keys = set(_rows(payload["keys"]))
                    if not keys or not keys <= {r["key"] for r in obj["replies"]}:
                        raise ValueError("unknown reply")
                    data["read_keys"] = sorted(set(data.get("read_keys", [])) | keys)
            _save(path, data)
    return inbox(root)


def main():
    parser = argparse.ArgumentParser(description="本机讨论日检，仅读写跟踪记录")
    parser.add_argument("action", choices=("due", "record"))
    parser.add_argument("id", nargs="?")
    args = parser.parse_args()
    try:
        if args.action == "due":
            feed = inbox(ROOT)
            print(json.dumps({"invalid": feed["invalid"], "threads": [
                dict(id=t["id"], kind=t["kind"], comment_url=t["comment_url"], mine=[m["url"] for m in t["mine"]],
                     until=t["until"], known=[r["url"] for r in t["replies"]],
                     pending_summary=[r["url"] for r in t["replies"] if not r["summary"]])
                for t in feed["threads"] if t["active"]
            ]}, ensure_ascii=False))
        else:
            n = record(ROOT, args.id, json.load(sys.stdin))
            print(f"已更新本机记录，新增 {n} 条回复")
    except (OSError, ValueError, TypeError, AttributeError, LookupError, OverflowError, RecursionError):
        parser.error("未写入，请检查记录格式、跟踪期限和文件权限")


if __name__ == "__main__":
    main()
