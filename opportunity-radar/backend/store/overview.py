"""Read-only projection of demand evidence, shared by the overview and its drill-downs."""
from collections import Counter
from datetime import timedelta
import json
import re
import unicodedata
from urllib.parse import urlsplit

from . import _review_rows, categories, evidence
from .. import signals
from ..ai import policy
from ..collectors.forums import canonical_topic


def _url_key(url):
    # A curated entry and a raw observation can point at the same page. Keep
    # meaningful query strings (e.g. Hacker News item IDs) and comment anchors.
    # Forum feeds omit the mutable slug, while a manual citation may retain it.
    parts = urlsplit(canonical_topic(url) or url)
    return (parts.netloc.lower(), parts.path.rstrip("/"), parts.query, parts.fragment)


def _candidates(db, start, end, root):
    rows = _review_rows(db, categories.descriptions(root))
    # Pick a single representative across domains before applying the domain
    # filter. Manual classifications win, then the reviewed research ledger.
    entries = db.execute("""
        SELECT id, identity, revision, date, source, kind, url, title, excerpt,
               domain, stage, result
    """ + rows + """
        WHERE date BETWEEN ? AND ? AND kind IN ('GitHub 议题','公开讨论','需求证据')
        ORDER BY domain_source='manual' DESC, kind='需求证据' DESC, date DESC, id DESC
    """, (start, end))
    seen = set()
    for entry in entries:
        key = _url_key(entry["url"])
        if key in seen:
            continue
        seen.add(key)
        if entry["stage"] == "ignored":
            continue
        item = dict(entry)
        result = item.pop("result")
        item["analysis"] = json.loads(result) if result else None
        yield item


def _alternative(analysis):
    # Use only an existing extraction for this exact revision. Exclude empty
    # answers from older prompt versions as well as the current "未知" marker.
    value = analysis.get("alternative")
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    normalized = unicodedata.normalize("NFKC", text)
    if (not re.search(r"[\u3400-\u9fff]", normalized) or policy._PRIVATE.search(normalized)
            or re.search(r"[<>]", normalized)):
        return ""
    if re.fullmatch(r"(?:原文|文中|作者|用户)?(?:尚|暂|并)?(?:未知|不详|不明|不明确|未提及|未说明|未提供|"
                    r"没有提及|未描述|无|没有|无法判断|未找到)(?:明确的?)?(?:现有做法|现有办法|现有方案|"
                    r"替代办法|替代方案|信息|内容|证据)?[.。!！…]*", normalized):
        return ""
    return text if len(text) <= 140 else text[:139] + "…"


def _reference(row):
    # Stable evidence fields are sufficient to recheck revisions in the review
    # board. Keep private notes and full analysis records out of this endpoint.
    analysis = row["analysis"] or {}
    summary = analysis.get("summary")
    return dict(observation=row["id"], identity=row["identity"], revision=row["revision"],
                fingerprint=evidence.fingerprint(row), url=row["url"], title=row["title"],
                date=row["date"], source=row["source"], kind=row["kind"], stage=row["stage"],
                domain=row["domain"], payment=signals.payment(row), alternative=_alternative(analysis),
                excerpt=row["excerpt"][:350], summary=summary if summary and summary != "未知" else "")


def _compare(db, root, groups, items, previous_start, previous_end):
    # Select URL winners independently for each window before restricting to
    # the displayed domains. Previous counts must include one-off topics too.
    domains = {group["domain"] for group in groups}
    current = Counter(row["domain"] for row in items)
    prior = [row for row in _candidates(db, str(previous_start), str(previous_end), root)
             if row["domain"] in domains]
    totals = Counter(row["domain"] for row in prior)
    counts = {domain + "/" + topic[0]: len(rows)
              for domain, topic, rows in signals.grouped(prior, previous_end)}
    for group in groups:
        domain = group["domain"]
        group.update(domain_total=current[domain], previous_domain_total=totals[domain],
                     previous=counts.get(group["key"], 0) if totals[domain] else None)


def read(db, today, domain="all", days=30, *, root=None):
    if domain not in ("all", *categories.DOMAINS) or days not in (7, 30, 90):
        raise ValueError("invalid overview scope")
    dates = [(today - timedelta(days=i)).isoformat() for i in reversed(range(days))]
    items = {row["id"]: row for row in _candidates(db, dates[0], dates[-1], root)
             if domain == "all" or row["domain"] == domain}
    daily = Counter(r["date"] for r in items.values())
    groups = signals.build(list(items.values()), today)
    previous_end = today - timedelta(days=days)
    previous_start = previous_end - timedelta(days=days - 1)
    if groups:
        _compare(db, root, groups, items.values(), previous_start, previous_end)
    # A valid cost signal can exist without a second report of the same task.
    payments = sorted((row["date"], row["id"]) for row in items.values() if signals._cost(row))
    payment_ids = [key for _, key in reversed(payments)]
    linked = {key for group in groups for key in group["ids"]}
    linked.update(payment_ids)
    return dict(start=dates[0], end=dates[-1], domain=domain, days=days,
                previous_start=str(previous_start), previous_end=str(previous_end), payment_ids=payment_ids,
                total=len(items), pending=sum(r["stage"] == "pending" for r in items.values()),
                daily=[dict(date=d, count=daily[d]) for d in dates],
                sources=dict(Counter(r["source"] for r in items.values()).most_common()),
                groups=groups, evidence={i: _reference(items[i]) for i in sorted(linked)})
