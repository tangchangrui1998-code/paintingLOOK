"""One public, credential-free post or comment lookup. Return only verified tree metadata."""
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
_POST = re.compile(r"https://www\.reddit\.com/r/([a-z0-9_]{1,32})/comments/([a-z0-9]{1,32})/")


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


def _removed(row, field="body"):
    return row.get(field) in ("[deleted]", "[removed]") or bool(row.get("removed_by_category"))


def _visible_author(row):
    author = row.get("author")
    return (isinstance(author, str) and author and author.strip() == author and not author.startswith("[")
            and not row.get("author_is_blocked"))


def _visible(row):
    body = row.get("body")
    return (not _removed(row) and _visible_author(row)
            and isinstance(body, str) and body.strip() and body not in ("[unavailable]", "[blocked]"))


def _tree(payload, sub, post, target):
    if not isinstance(payload, list) or len(payload) != 2:
        raise ValueError("unexpected response")
    posts, post_page = _listing(payload[0])
    roots, root_page = _listing(payload[1])
    thread = _thing(posts[0], "t3")
    if len(posts) != 1 or thread.get("id") != post or thread.get("subreddit", "").lower() != sub.lower():
        raise ValueError("different thread")
    link = "t3_" + post
    partial = (post_page or root_page or type(thread.get("locked")) is not bool
               or type(thread.get("archived")) is not bool)
    if target is None:
        root = thread
        if _removed(thread, "selftext"):
            return {"status": "deleted", "replies": []}
        if not _visible_author(thread) or thread.get("selftext") in ("[unavailable]", "[blocked]"):
            raise ValueError("cannot identify the post author")
    else:
        # A comment lookup must never descend into a sibling, even within the right post.
        rows = [_thing(node, "t1") for node in roots]
        root, = [item for item in rows if item.get("id") == target]
        if root.get("link_id") != link or root.get("subreddit", "").lower() != sub.lower():
            raise ValueError("different comment")
        if _removed(root):
            return {"status": "deleted", "replies": []}
        if not _visible(root):
            raise ValueError("cannot identify the original author")
        partial |= len(roots) != 1 or type(root.get("locked")) is not bool

    base = f"https://{_HOST}/r/{sub}/comments/{post}/comment/"
    seen = {target} if target else set()
    results = []
    pending = [root]
    while pending:
        parent = pending.pop()
        # Direct post replies live in the second listing, with t3_ rather than t1_ parents.
        parent_id = link if parent is thread else "t1_" + parent["id"]
        replies = payload[1] if parent is thread else parent.get("replies")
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
                    or child.get("parent_id") != parent_id or child.get("link_id") != link
                    or (target is None and len(cid) > 32)
                    or not isinstance(child.get("subreddit"), str) or child["subreddit"].lower() != sub.lower()):
                # Includes 'more' placeholders and malformed/unrelated branches.
                partial = True
                continue
            seen.add(cid)
            pending.append(child)
            if not _visible(child):
                partial = True
                continue
            if (child["author"].casefold() == root["author"].casefold()
                    or (target is None and child.get("is_submitter") is True)):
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
                            "parent_url": "" if parent is thread else base + parent["id"] + "/",
                            "posted_at": posted_at})

    # Counts can signal a truncated listing. They never create synthetic replies.
    if target is None and "num_comments" in thread:
        count = thread["num_comments"]
        partial |= type(count) is not int or count != len(seen)
    locked = any(flag is True for flag in (root.get("locked"), thread.get("locked"), thread.get("archived")))
    status = "partial" if partial else "locked" if locked else "ok"
    return {"status": status, "replies": sorted(results, key=lambda item: item["posted_at"])}


def fetch_replies(comment_url: str) -> dict:
    """Read at most one bounded response. Failure is never proof of no replies or removal."""
    unavailable = {"status": "unavailable", "replies": []}
    match = _COMMENT.fullmatch(comment_url) if isinstance(comment_url, str) else None
    if match:
        sub, post, target = match.groups()
        path = f"/r/{sub}/comments/{post}/comment/{target}/.json?context=0&limit=100&raw_json=1"
    elif isinstance(comment_url, str) and (match := _POST.fullmatch(comment_url)):
        sub, post = match.groups()
        target = None
        path = f"/r/{sub}/comments/{post}/.json?limit=100&raw_json=1"
    else:
        return unavailable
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
