"""Read only public feeds. A result is a lead for review, not a validated need."""
import html
from functools import partial
import json
import re
from time import monotonic
import xml.etree.ElementTree as ET
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import forums
from .domain_queries import SAMPLES, issue_query, selected
from ..ai.policy import AnalysisError, public_fields
from ..store import categories


def fetch(url, as_json=True):
    req = Request(url, headers={"User-Agent": "OpportunityRadar/1.0 (public product research)"})
    with urlopen(req, timeout=22) as response:
        data = response.read(8_000_001)
    if len(data) > 8_000_000:
        raise ValueError("response too large")
    return json.loads(data) if as_json else data


def plain(text):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text or "")).split())


_DUMP = re.compile(
    r"```|~~~|<pre\b|<!--|Traceback \(|^\s*(?:#+\s*)?(?:logs?|system info(?:rmation)?|"
    r"stack trace|workflow(?: file| json)?|environment|debug output|error log)\s*(?:$|:)|"
    r"^\s*\[?(?:\d{4}-\d\d-\d\d[ T]\d\d:\d\d|INFO|WARN(?:ING)?|DEBUG|ERROR)\b", re.I | re.M)
_VIDEO = re.compile(r"\b(ai.video|video generation|generat.{0,12}video|comfyui|kling\b|seedance|"
                    r"veo [23]|text.to.video|image.to.video|ai.film)", re.I)
_FILM = re.compile(r"\b(video|filmmaking|films?|storyboards?|footage|dubbing|shorts|reels)\b", re.I)


def _excerpt(text):
    # Strip code blocks, diagnostic sections and links before storing any text.
    block = re.sub(r"<!--.*?-->", " ", (text or "")[:4096], flags=re.S)
    body = _DUMP.split(block, maxsplit=1)[0]
    return re.sub(r"https?://\S+", "", plain(body), flags=re.I).strip()


def _safe(source, kind, title, body):
    # Apply the existing model privacy guard even if model analysis is disabled.
    # Keep a safe title when the issue body contains a path or contact address.
    try:
        public_fields(dict(source=source, kind=kind, title=title))
    except AnalysisError:
        return "内容已隐藏，点击查看原文", ""
    try:
        public_fields(dict(source=source, kind=kind, title=title, excerpt=body))
    except AnalysisError:
        body = ""
    return title, body


class PartialFeed(Exception):
    """Earlier completed queries can be committed with an unsuccessful receipt."""

    def __init__(self, rows, detail):
        super().__init__(detail)
        self.rows = rows


def failure_reason(exc):
    """Keep retry evidence, never the request URL, error body or user text."""
    return f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__


def _sample(since, queries, search):
    rows, limited = {}, set()
    deadline = monotonic() + 50
    for index, (sample, term) in enumerate(queries):
        try:
            if monotonic() >= deadline:
                raise TimeoutError
            batch, capped = search(since, sample, term)
        except Exception as exc:
            detail = f"{sample.domain} · {failure_reason(exc)}，已完成 {index}/{len(queries)} 组，保留已取资料"
            raise PartialFeed(list(rows.values()), detail) from None
        if capped:
            limited.add(sample.domain)
        for row in batch:
            rows[row[0]] = row
    domains = {sample.domain for sample, _ in queries}
    scope = queries[0][0].domain if len(domains) == 1 else f"{len(domains)} 个领域"
    detail = f"{scope} · {len(queries)} 组抽样"
    if limited:
        detail += " · 可能截断 " + "、".join(sorted(limited))
    return list(rows.values()), detail


def _issues(since, sample, term):
    params = {"q": issue_query(since.date(), sample.repos, term),
              "sort": "created", "order": "desc", "per_page": sample.limit}
    result = fetch("https://api.github.com/search/issues?" + urlencode(params))
    items = []
    for row in result["items"][:sample.limit]:
        if "pull_request" in row or (row.get("user") or {}).get("type") == "Bot":
            continue
        title, body = _safe("GitHub", "GitHub 议题", row["title"], _excerpt(row.get("body")))
        items.append((row["html_url"], row["created_at"], title, body, row["state"]))
    return items, result["incomplete_results"] or result["total_count"] > min(len(result["items"]), sample.limit)


def github(since, domain="all", *, samples=SAMPLES):
    return _sample(since, [(sample, sample.issue) for sample in selected(domain, samples)], _issues)


def _comment_pattern(sample, term):
    if sample.comments == selected(sample.domain)[0].comments:
        return _VIDEO if sample.domain == "视频与剪辑" else re.compile(r"\b" + re.escape(term) + r"s?\b", re.I)
    # A custom video query may be about editing or subtitles. Do not
    # discard it just because it is outside the stock generative-AI filter.
    left = r"(?<!\w)" if term[0].isascii() else ""
    right = r"s?(?!\w)" if term[-1].isascii() and term[-1].isalnum() else ""
    return re.compile(left + re.escape(term) + right, re.I | re.ASCII)


def _comments(since, sample, term):
    params = {"query": term, "tags": "comment", "hitsPerPage": sample.limit,
              "numericFilters": f"created_at_i>{int(since.timestamp())}"}
    result = fetch("https://hn.algolia.com/api/v1/search_by_date?" + urlencode(params))
    items = []
    pattern = _comment_pattern(sample, term)
    for row in result["hits"][:sample.limit]:
        body = _excerpt(row.get("comment_text"))
        if not pattern.search(body) or not re.fullmatch(r"[0-9]+", str(row["objectID"])):
            continue
        title, body = _safe("Hacker News", "公开讨论", row.get("story_title") or body[:90], body)
        items.append(("https://news.ycombinator.com/item?id=" + str(row["objectID"]),
                      row["created_at"], title, body, ""))
    return items, result.get("nbHits", len(result["hits"])) > sample.limit


def hn(since, domain="all", *, samples=SAMPLES):
    queries = [(sample, term) for sample in selected(domain, samples) for term in sample.comments]
    return _sample(since, queries, _comments)


def producthunt(since, domain="all"):
    feed = ET.fromstring(fetch("https://www.producthunt.com/feed", False))
    items = []
    entries = feed.findall("{*}entry")
    if not entries:
        raise ValueError("empty feed")
    for entry in entries[:100]:
        title = entry.findtext("{*}title", "")
        body = _excerpt(entry.findtext("{*}content", "")).split("Discussion | Link")[0].strip()
        topic = "视频与剪辑" if _FILM.search(title+" "+body) else categories.classify("", title, body)[0]
        if topic in categories.TOPICS and domain in ("all", topic):
            title, body = _safe("Product Hunt", "产品发布", title, body)
            items.append((entry.find("{*}link").get("href"), entry.findtext("{*}published"),
                          title, body, ""))
    return items, "最新 Atom 列表，仅作竞品线索" + (" · 截断至 100 条" if len(entries) > 100 else "")


SOURCES = {"GitHub": github, "Hacker News": hn, "Product Hunt": producthunt}
SOURCES.update({name: partial(forums.read, name) for name in forums.FORUMS})
