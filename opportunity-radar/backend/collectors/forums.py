"""Single-page public Discourse feeds. Only fixed URLs are ever requested."""
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
import html
from html.parser import HTMLParser
import re
from typing import NamedTuple
import unicodedata
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ET

from ..ai.policy import _PRIVATE
from ..common import UTC, stamp


class Forum(NamedTuple):
    domain: str
    url: str
    categories: tuple


FORUMS = {
    "Shotcut": Forum("视频与剪辑", "https://forum.shotcut.org/latest.rss",
                     ("Help/How To", "Suggestion", "Bug")),
    "Audacity": Forum("音频与语音", "https://forum.audacityteam.org/latest.rss",
                      ("Windows", "macOS", "GNU/Linux", "Audio Processing", "Audacity 3 Help Forum",
                       "Audacity 4", "Feedback and Discussion Forum", "Recording Equipment")),
    "Krita Artists": Forum("图像与设计", "https://krita-artists.org/latest.rss",
                           ("General Questions", "Input Device Support", "Feature Requests",
                            "Bundles and resources help", "Support and Advice", "Report a Bug")),
    "n8n": Forum("AI 与自动化", "https://community.n8n.io/latest.rss",
                 ("Questions", "Feedback", "Feature Requests", "Help me Build my Workflow")),
    "LibreOffice": Forum("文档与数据", "https://ask.libreoffice.org/c/english/5.rss", ("English",)),
    "Docker": Forum("开发与运维", "https://forums.docker.com/latest.rss",
                    ("Docker Desktop", "Compose", "Swarm", "Image Builds", "Support", "General",
                     "Docker Engine", "Docker Hub", "Billing and Subscriptions", "Docker Sandbox", "Model Runner")),
    "Frappe": Forum("运营与商业", "https://discuss.frappe.io/latest.rss",
                    ("ERPNext", "Frappe HR", "Accounting", "Selling", "Buying", "Stock",
                     "Manufacturing", "CRM", "Integration", "Frappe CRM", "Frappe Helpdesk")),
}
_HOSTS = {urlsplit(f.url).netloc: source for source, f in FORUMS.items()}
_LIMIT = 30
_BYTES = 2_000_000
_TOPIC = re.compile(r"https://([a-z0-9.-]+)/t/([1-9][0-9]{0,17})")
_RECEIPT = re.compile(r"RSS 单页 · 检查 ([0-9]{1,2}) 条 · 异常 ([0-9]{1,2}) 条")
_RETRY = re.compile(r"(HTTP 429|HTTP 503|Cooldown) · 可重试 (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00)")


def topic_source(url):
    match = _TOPIC.fullmatch(url) if isinstance(url, str) else None
    return _HOSTS.get(match[1], "") if match else ""


def topic_domain(url):
    forum = FORUMS.get(topic_source(canonical_topic(url)))
    return forum.domain if forum else ""


def canonical_topic(url):
    # Only merge first-post topic URLs. A reply, query or fragment may identify
    # separate evidence. Never retain the mutable, user-controlled slug.
    if not isinstance(url, str):
        return ""
    match = re.fullmatch(r"https://([a-z0-9.-]+)/t/(?:(?![0-9]+/)[^/?#\s\\\x00-\x1f\x7f]+/)?"
                         r"([1-9][0-9]{0,17})/?", url)
    if not match or match[1] not in _HOSTS:
        return ""
    return "https://" + match[1] + "/t/" + match[2]


def applies(source, domain):
    return source not in FORUMS or domain in ("all", FORUMS[source].domain)


class _FixedFeed(HTTPRedirectHandler):
    # A moved forum needs an explicit update of both the feed and the topic host.
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url):
    if url not in {item.url for item in FORUMS.values()}:
        raise ValueError("unknown feed")
    request = Request(url, headers={"User-Agent": "OpportunityRadar/1.0 (public product research)",
                                    "Accept": "application/rss+xml, application/xml, text/xml"})
    with build_opener(_FixedFeed).open(request, timeout=15) as response:
        if response.status != 200:
            raise ValueError("unexpected feed status")
        return response.read(_BYTES + 1)


class _Text(HTMLParser):
    """Discard quoted posts, usernames, attachment links and code before indexing."""
    # Discourse puts changing post/participant counts in a <small> footer.
    # Excluding it prevents a new reply from looking like an edited question.
    ignore = {"a", "aside", "blockquote", "pre", "code", "script", "style", "noscript", "svg", "table", "small"}

    def __init__(self):
        super().__init__()
        self.hidden = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.ignore:
            self.hidden.append(tag)

    def handle_endtag(self, tag):
        if self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()

    def handle_data(self, text):
        if not self.hidden:
            self.parts.append(text)


def _clean(text):
    value = unicodedata.normalize("NFKC", text)
    if _PRIVATE.search(value):
        return ""
    return " ".join(value.split())


def _parse_item(forum, item):
    category = (item.findtext("category") or "").strip()
    if not category:
        raise ValueError("missing category")
    if category not in forum.categories or any(
            item.findtext("{*}" + flag) == "true" for flag in ("topicPinned", "topicArchived")):
        return None
    url = canonical_topic((item.findtext("link") or "").strip())
    if not url or urlsplit(url).netloc != urlsplit(forum.url).netloc:
        raise ValueError("invalid forum link")
    published = parsedate_to_datetime(item.findtext("pubDate") or "")
    if not published.tzinfo:
        raise ValueError("missing timezone")
    title = _clean(html.unescape(item.findtext("title") or ""))
    if not title:
        raise ValueError("missing or sensitive title")
    parser = _Text()
    parser.feed((item.findtext("description") or "")[:16000])
    parser.close()
    excerpt = _clean(" ".join(parser.parts))
    state = "closed" if item.findtext("{*}topicClosed") == "true" else ""
    return url, stamp(published), title[:300], excerpt[:450], state


def read(source, since, domain="all"):
    """Check one bounded RSS page, then let feeds.store enforce the full time window."""
    forum = FORUMS[source]
    if not applies(source, domain):
        raise ValueError("forum outside scope")
    raw = fetch(forum.url)
    if len(raw) > _BYTES:
        raise ValueError("feed too large")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("invalid feed encoding") from exc
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.I) or "\0" in text:
        raise ValueError("unsupported XML")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError("invalid feed") from exc
    items = root.findall("channel/item")[:_LIMIT]
    if root.tag != "rss" or not items:
        raise ValueError("missing RSS items")
    rows, skipped = {}, 0
    for item in items:
        try:
            row = _parse_item(forum, item)
        except (ValueError, OverflowError, TypeError, IndexError, AssertionError):
            skipped += 1
            continue
        if row and row[0] not in rows and datetime.fromisoformat(row[1]) >= since:
            rows[row[0]] = row
    if skipped == len(items):
        raise ValueError("no valid RSS items")
    return list(rows.values()), f"RSS 单页 · 检查 {len(items)} 条 · 异常 {skipped} 条"


def diagnosis(detail):
    """Only expose counts, recognized HTTP outcomes and a validated retry time."""
    sample = _RECEIPT.fullmatch(detail)
    if sample and 0 <= int(sample[2]) <= int(sample[1]) <= _LIMIT:
        return dict(truncated=int(sample[1]) == _LIMIT, skipped=int(sample[2]))
    match = _RETRY.fullmatch(detail)
    if match:
        try:
            return dict(failure=match[1], retry_at=stamp(datetime.fromisoformat(match[2])))
        except ValueError:
            pass
    return {}


def retry_detail(error, now):
    """Respect both forms of Retry-After. No automatic retry or worker sleeps."""
    header = (error.headers or {}).get("Retry-After", "").strip()
    if error.code != 429 and not (error.code == 503 and header):
        return f"HTTP {error.code}"
    try:
        if re.fullmatch(r"[0-9]+", header):
            until = now + timedelta(seconds=int(header))
        else:
            until = parsedate_to_datetime(header)
            if not until.tzinfo:
                raise ValueError("missing timezone")
        until = max(until, now + timedelta(minutes=1))
    except (ValueError, OverflowError, TypeError, IndexError):
        until = now + timedelta(minutes=15)
    return f"HTTP {error.code} · 可重试 {stamp(until)}"


def cooldown(db, source, now):
    """The last attempt survives across server restarts and CLI invocations."""
    row = db.execute("SELECT detail FROM runs WHERE source=? ORDER BY id DESC LIMIT 1", (source,)).fetchone()
    until = diagnosis(row[0] or "").get("retry_at") if row else None
    if until and datetime.fromisoformat(until) > now:
        return "Cooldown · 可重试 " + until
    return ""
