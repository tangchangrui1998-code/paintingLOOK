"""Read-only matches for private keyword filters and saved overview topics."""
from datetime import timedelta
from itertools import islice
import re
import unicodedata

from . import signals
from .store import categories, overview

MAX_REQUEST = 256 * 1024
_FIELDS = {"id", "domain", "topic", "include", "exclude"}


def valid_text(value, limit=48):
    return (isinstance(value, str) and 1 <= len(value) <= limit and value == value.strip()
            and value == value.strip("\ufeff")
            and not re.search(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", value)
            and len(value.encode("utf-16-le")) <= 2 * limit)


def valid_rule(rule):
    """Shared with notebook validation. Removed topics remain restorable."""
    if not isinstance(rule, dict) or set(rule) != _FIELDS:
        return False
    key, domain, topic = rule["id"], rule["domain"], rule["topic"]
    if (not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", key)
            or key in ("__proto__", "prototype", "constructor")
            or domain not in ("all", *categories.DOMAINS) or not isinstance(topic, str)):
        return False
    include, exclude = rule["include"], rule["exclude"]
    if topic:
        return (domain not in ("all", "未分类") and include == [] and exclude == []
                and bool(re.fullmatch(re.escape(domain) + r"/[a-z0-9-]{1,64}", topic)))
    return (isinstance(include, list) and 1 <= len(include) <= 12
            and isinstance(exclude, list) and len(exclude) <= 12
            and all(valid_text(word) for word in include + exclude))


def _normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _searchable(row):
    # Preserve field boundaries, so a phrase cannot span a title and an excerpt.
    summary = (row["analysis"] or {}).get("summary") or ""
    body = row["excerpt"]
    if row["kind"] == "需求证据":
        # Generated ledger labels such as "未核实付费" must not make every
        # record match a payment search. Expose checked cost signals separately.
        body = body.partition("\n费用证据 · ")[0].removeprefix("事实摘要 · ")
    return "\n".join(_normalize(part) for part in
                     (row["title"], body, summary if summary != "未知" else ""))


def _terms(words):
    # Literal phrases only. ASCII word edges avoid "ai" in "failed" while
    # letting "AI" match "本地AI工具". No user-controlled regex syntax.
    for word in words:
        term = _normalize(word)
        if not term:
            raise ValueError("empty keyword")
        left = r"(?<!\w)" if re.match(r"\w", term[0], re.ASCII) else ""
        right = r"(?!\w)" if re.match(r"\w", term[-1], re.ASCII) else ""
        yield word, term, re.compile(left + re.escape(term) + right, re.ASCII)


def _hits(text, terms):
    for word, term, pattern in terms:
        if term in text and pattern.search(text):
            yield word


def _period(db, start, end, root, filters, *, hits=None):
    # Compute the same URL winners as overview.read for each independent date
    # window. Reuse the query, topic grouping and normalized text across rules.
    rows = list(overview._candidates(db, str(start), str(end), root))
    rows.sort(key=lambda row: (row["date"], row["id"]), reverse=True)
    domains = {row["domain"] for row in rows}
    if rows:
        domains.add("all")
    topics = {}
    if any(rule["topic"] for rule, _, _ in filters):
        for domain, topic, group in signals.grouped(rows, end):
            topics[domain + "/" + topic[0]] = {r["id"] for r in group}
    searchable = [(row, _searchable(row)) for row in rows] if any(
        not rule["topic"] for rule, _, _ in filters) else []
    matches = {}
    for rule, include, exclude in filters:
        if rule["topic"]:
            ids = topics.get(rule["topic"], set())
            selected = [row for row in rows if row["id"] in ids]
        else:
            selected = []
            if hits is not None:
                hits[rule["id"]] = {}
            for row, text in searchable:
                if rule["domain"] not in ("all", row["domain"]):
                    continue
                words = _hits(text, include)
                first = next(words, None)
                if first is None or any(_hits(text, exclude)):
                    continue
                selected.append(row)
                if hits is not None:
                    hits[rule["id"]][row["id"]] = [first, *islice(words, 2)]
        matches[rule["id"]] = selected
    return matches, domains


def read(db, today, data, *, root=None):
    if not isinstance(data, dict) or set(data) != {"days", "rules"}:
        raise ValueError("invalid query")
    days, rules = data["days"], data["rules"]
    if (type(days) is not int or days not in (7, 30, 90)
            or not isinstance(rules, list) or not 1 <= len(rules) <= 30
            or not all(valid_rule(row) for row in rules)
            or len({row["id"] for row in rules}) != len(rules)):
        raise ValueError("invalid monitor range or rules")
    filters = [(r, tuple(_terms(r["include"])), tuple(_terms(r["exclude"]))) for r in rules]
    start = today - timedelta(days=days - 1)
    previous_start = start - timedelta(days=days)
    previous_end = start - timedelta(days=1)
    hits = {}
    current, _ = _period(db, start, today, root, filters, hits=hits)
    previous, available = _period(db, previous_start, previous_end, root, filters)
    results, evidence = [], {}
    for rule in rules:
        key = rule["id"]
        matches = current[key]
        result = dict(id=key, ids=[r["id"] for r in matches], previous=len(previous[key]),
                      previous_available=rule["domain"] in available)
        if not rule["topic"]:
            result["hits"] = hits[key]
        elif rule["topic"] not in signals.topic_keys(rule["domain"]):
            result["missing"] = True
        results.append(result)
        for row in matches:
            if row["id"] not in evidence:
                evidence[row["id"]] = dict(overview._reference(row), domain=row["domain"], cost=signals._cost(row))
    return dict(start=str(start), end=str(today), previous_start=str(previous_start),
                previous_end=str(previous_end), results=results, evidence=evidence)
