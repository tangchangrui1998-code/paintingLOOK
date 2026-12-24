"""Pure Reddit permalink parsing shared by local reports, handoff and watches."""
import re
from urllib.parse import urlsplit

THREAD = r"/r/([a-zA-Z0-9_]{1,32})/comments/([a-zA-Z0-9]{1,32})"
POST = re.compile(THREAD + r"(?:/([\w-]+))?/?")
COMMENT = re.compile(THREAD + r"/[\w-]+/([a-zA-Z0-9]{1,32})/?")


def _reddit_link(value, pattern):
    """Accept only explicit Reddit permalinks. Never follow redirects or store share metadata."""
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\s\\\x00-\x1f<>]", value):
        raise ValueError("use Reddit permalink")
    url = urlsplit(value)
    match = pattern.fullmatch(url.path)
    if (url.scheme != "https" or not match or
            url.netloc.lower() not in ("reddit.com", "www.reddit.com", "old.reddit.com", "m.reddit.com")):
        raise ValueError("use Reddit permalink")
    sub, thread, tail = match.groups()
    return f"https://www.reddit.com/r/{sub.lower()}/comments/{thread.lower()}/", tail


def postlink(value):
    base, slug = _reddit_link(value, POST)
    if slug and slug.lower() == "comment":
        raise ValueError("missing comment id")
    return base


def comment_links(value):
    base, comment = _reddit_link(value, COMMENT)
    return base, base + "comment/" + comment.lower() + "/"


def target_links(value):
    """One post and one precise reply target, shared by discovery and handoff."""
    try:
        return comment_links(value)
    except ValueError:
        post = postlink(value)
        return post, post
