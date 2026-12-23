"""One public, credential-free comment lookup. Only verified tree metadata leaves this module."""
from contextlib import closing
from datetime import datetime
import http.client
import json
import re

from ..common import UTC, stamp

_HOST = "www.reddit.com"
_LIMIT = 1_048_576
_COMMENT = re.compile(
    r"https://www\.reddit\.com/r/([a-zA-Z0-9_]{1,64})/comments/([a-z0-9]{1,64})/comment/([a-z0-9]{1,64})/")


def _listing(node):
    if not isinstance(node, dict) or node.get("kind") != "Listing":
        raise ValueError("missing listing")
    data = node["data"]
    if not isinstance(data, dict) or not isinstance(data.get("children"), list):
        raise ValueError("missing children")
    return data["children"], any(data.get(key, True) is not None for key in ("before", "after"))


def _thing(node, kind):
    if not isinstance(node, dict) or node.get("kind") != kind or not isinstance(node.get("data"), dict):
        return {}
    return node["data"]


def _removed(row):
    return row.get("body") in ("[deleted]", "[removed]") or bool(row.get("removed_by_category"))


def _visible(row):
    author, body = row.get("author"), row.get("body")
    return (not _removed(row) and isinstance(author, str) and author.strip() and not author.startswith("[")
            and isinstance(body, str) and body.strip() and body not in ("[unavailable]", "[blocked]")
            and not row.get("author_is_blocked"))


def _tree(payload, sub, post, target):
    if not isinstance(payload, list) or len(payload) != 2:
        raise ValueError("unexpected response")
    posts, post_page = _listing(payload[0])
    roots, root_page = _listing(payload[1])
    thread = _thing(posts[0], "t3")
    if len(posts) != 1 or thread.get("id") != post or thread.get("subreddit", "").lower() != sub.lower():
        raise ValueError("different thread")
    rows = [_thing(node, "t1") for node in roots]
    root, = [item for item in rows if item.get("id") == target]
    link = "t3_" + post
    if root.get("link_id") != link or root.get("subreddit", "").lower() != sub.lower():
        raise ValueError("different comment")
    if _removed(root):
        return {"status": "deleted", "replies": []}
    if not _visible(root):
        raise ValueError("cannot identify the original author")

    # Context is zero. Never descend into a sibling or infer a reply from the post's total.
    partial = (post_page or root_page or len(roots) != 1 or type(root.get("locked")) is not bool
               or type(thread.get("locked")) is not bool or type(thread.get("archived")) is not bool)
    base = f"https://{_HOST}/r/{sub}/comments/{post}/comment/"
    seen = {target}
    results = []
    pending = [root]
    while pending:
        parent = pending.pop()
        replies = parent.get("replies")
        if replies == "":
            continue
        try:
            children, paged = _listing(replies)
        except (ValueError, KeyError):
            partial = True
            continue
        partial |= paged
        for node in children:
            child = _thing(node, "t1")
            cid = child.get("id")
            if (not isinstance(cid, str) or not re.fullmatch(r"[a-z0-9]{1,64}", cid) or cid in seen
                    or child.get("parent_id") != "t1_" + parent["id"] or child.get("link_id") != link
                    or child.get("subreddit", "").lower() != sub.lower()):
                # Includes 'more' placeholders and malformed/unrelated branches.
                partial = True
                continue
            seen.add(cid)
            pending.append(child)
            if not _visible(child):
                partial = True
                continue
            if child["author"].casefold() == root["author"].casefold():
                continue  # Its children may still be replies from other people.
            when = child.get("created_utc")
            try:
                if type(when) not in (int, float) or when <= 0:
                    raise ValueError()
                posted_at = stamp(datetime.fromtimestamp(when, UTC))
            except (ValueError, OverflowError, OSError):
                partial = True
                continue
            results.append({"url": base + cid + "/", "kind": "direct" if parent is root else "nested",
                            "parent_url": base + parent["id"] + "/", "posted_at": posted_at})

    locked = any(flag is True for flag in (root.get("locked"), thread.get("locked"), thread.get("archived")))
    status = "partial" if partial else "locked" if locked else "ok"
    return {"status": status, "replies": sorted(results, key=lambda item: item["posted_at"])}


def fetch_replies(comment_url: str) -> dict:
    """Read at most one bounded response. Failure is never proof of no replies or removal."""
    unavailable = {"status": "unavailable", "replies": []}
    match = _COMMENT.fullmatch(comment_url) if isinstance(comment_url, str) else None
    if not match:
        return unavailable
    sub, post, target = match.groups()
    path = f"/r/{sub}/comments/{post}/comment/{target}/.json?context=0&limit=100&raw_json=1"
    try:
        with closing(http.client.HTTPSConnection(_HOST, timeout=8)) as conn:
            conn.request("GET", path, headers={"Accept": "application/json", "Cache-Control": "no-cache",
                                               "User-Agent": "OpportunityRadar/1.0 (public comment check)"})
            with conn.getresponse() as reply:
                content_type = reply.getheader("Content-Type", "").split(";")[0].strip().lower()
                if reply.status != 200 or content_type != "application/json":
                    return unavailable
                if not 0 <= int(reply.getheader("Age", "0")) <= 300:
                    return unavailable
                raw = reply.read(_LIMIT + 1)
                if len(raw) > _LIMIT:
                    return unavailable
        return _tree(json.loads(raw), sub, post, target)
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, IndexError,
            AttributeError, RecursionError, OverflowError):
        return unavailable
