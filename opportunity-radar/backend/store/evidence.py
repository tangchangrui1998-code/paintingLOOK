"""Map the existing public feeds and research ledger to the observation schema.

The mapping is intentionally explicit: no unrestricted filesystem scan, user
notebook, tracking file, collector metadata or raw account object is ingested.
"""
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit

from ..collectors.forums import FORUMS, canonical_topic, topic_source
from ..common import TZ, check_url


FEEDS = {
    "GitHub": ("GitHub 议题", {"github.com", "www.github.com"}),
    "Hacker News": ("公开讨论", {"news.ycombinator.com"}),
    "Product Hunt": ("产品发布", {"www.producthunt.com", "producthunt.com"}),
}


@dataclass(frozen=True)
class Evidence:
    identity: str
    date: str
    source: str
    kind: str
    url: str
    title: str
    excerpt: str
    eligible: bool = False
    # Public editorial label used only for local classification. Exclude it
    # from version comparison and the machine extraction payload.
    domain_hint: str = ""


def fingerprint(row):
    """Compare evidence across indexes whose revision counters start independently."""
    values = [row[key] for key in ("identity", "source", "kind", "url", "title", "excerpt")]
    # A repository's date is the local sampling day, not part of its content.
    if row["kind"] != "开源仓库":
        values.append(row["date"])
    return sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def _host(url):
    if not isinstance(url, str) or re.search(r"[\x00-\x1f\x7f]", url):
        raise ValueError("invalid evidence URL")
    return urlsplit(check_url(url)).netloc.lower()


def _day(value):
    if not isinstance(value, str):
        raise ValueError("invalid date")
    if len(value) == 10:
        return date.fromisoformat(value).isoformat()
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not dt.tzinfo:
        raise ValueError("expected timezone")
    return dt.astimezone(TZ).date().isoformat()


def _describe(record, fields):
    return "\n".join(f"{label} · {record[key]}" for key, label in fields if record.get(key))


def valid_forum_origin(source, url):
    """Forum names and canonical topic links must identify the same site."""
    if source in FORUMS:
        return source == topic_source(url)
    return not canonical_topic(url)


def rows(db, ledger, discovery):
    # The collector enforces one row per lead URL. Stream those from SQLite.
    for row in db.execute("SELECT url,source,published,title,excerpt FROM leads ORDER BY published,url"):
        source, url = row["source"], row["url"]
        if not valid_forum_origin(source, url):
            continue
        if source in FORUMS:
            # Forum topics participate in local demand research only.
            yield Evidence("lead:" + url, _day(row["published"]), source, "公开讨论", url,
                           row["title"], row["excerpt"], eligible=False)
            continue
        kind, hosts = FEEDS.get(source, ("公开线索", ()))
        yield Evidence("lead:" + url, _day(row["published"]), source, kind, url,
                       row["title"], row["excerpt"], _host(url) in hosts)

    # The same repository can appear in two scouting pools under different
    # names after a rename. Keep only its newest per-batch snapshot. Ties use
    # the last input, as with the existing hand-maintained research ledger.
    latest = {}
    for item in _snapshots(ledger, discovery):
        if item.identity not in latest or item.date >= latest[item.identity].date:
            latest[item.identity] = item
    yield from latest.values()


def _snapshots(ledger, discovery):
    # Repository names may change. Daily counters remain in the scout snapshot
    # and never enter the inference input or create a new evidence version.
    for repo in discovery.get("repos", ()):
        if repo.get("private"):
            continue
        name = repo["name"]
        if not re.fullmatch(r"[\w-]+/(?!\.{1,2}$)[\w.-]+", name, re.ASCII):
            raise ValueError("invalid public repository")
        description = repo.get("intro") or ""
        yield Evidence("repo:" + str(int(repo["id"])), _day(repo["day"]), "GitHub",
                       "开源仓库", "https://github.com/" + name, name, description, True,
                       repo.get("introZh", ""))

    # Human-authored evidence is separately addressable even if the same URL
    # appeared as a raw lead. None of these editorial fields enter model input.
    for need in ledger.get("needs", ()):
        url = need["url"]
        _host(url)
        text = _describe(need, (("note", "事实摘要"), ("pay", "费用证据")))
        yield Evidence("need:" + url.rstrip("/"), _day(need["date"]), need["source"],
                       "需求证据", url, need["topic"], text)

    for product in ledger.get("products", ()):
        _host(product["url"])
        if product.get("review"):
            _host(product["review"])
        text = _describe(product, (("group", "方向"), ("feature", "功能"), ("price", "价格"),
                                   ("complaint", "反馈"), ("review", "反馈来源"), ("alternative", "替代")))
        yield Evidence("product:" + product["name"], _day(product["recorded"]), "竞品监控",
                       "竞品记录", product["url"], product["name"], text, domain_hint=product.get("group", ""))

    for case in discovery.get("income", ()):
        urls = case["urls"]
        if not urls:
            raise ValueError("missing source link")
        for url in urls:
            _host(url)
        text = _describe(case, (("title", "案例"), ("amount", "金额"), ("basis", "依据"),
                                ("design", "设计"), ("path", "获客"), ("limits", "局限")))
        if len(urls) > 1:
            text += "\n补充来源 · " + " ".join(urls[1:])
        yield Evidence("income:" + case["name"], _day(case["recorded"]), "收入案例",
                       "收入案例", urls[0], case["name"], text, domain_hint=case.get("area", ""))
