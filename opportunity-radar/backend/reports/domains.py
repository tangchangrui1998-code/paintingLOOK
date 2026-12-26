"""Scope the local workspace without altering the shared ledger or exported reports."""
from .. import store
from ..collectors import feeds
from ..collectors.forums import canonical_topic
from ..store import categories


def _known(lookup, url):
    # Hand-curated entries sometimes omit the final slash. Never strip queries
    # (HN story IDs) or fragments, which can identify different evidence.
    if not url or "?" in url or "#" in url:
        return lookup.get(url)
    url = canonical_topic(url) or url
    return lookup.get(url) or lookup.get(url[:-1] if url.endswith("/") else url + "/")


def _infer(row, title, detail, description="", url=""):
    if row.get("domain") in categories.DOMAINS:
        return row["domain"]
    return categories.automatic(description, title, detail, url)


def domain_for_repo(row, lookup):
    """Use the same source key for live GitHub results and saved case requests."""
    url = "https://github.com/" + row["name"]
    return _known(lookup, url) or _infer(
        row, row["name"], row.get("intro", ""), row.get("introZh", ""))


def _direct(row, kind, lookup):
    """Return the original primary URL and the corresponding review assignment."""
    if kind == "repos":
        return "https://github.com/" + row["name"], domain_for_repo(row, lookup)
    url = row["urls"][0] if kind == "income" else row["url"]
    known = _known(lookup, url)
    if known:
        return url, known
    if kind == "income":
        return url, _infer(row, row["title"], row["design"], row["area"])
    if kind == "products":
        return url, _infer(row, row["name"], row["feature"], row["group"])
    if kind == "needs":
        return url, _infer(row, row["topic"], row["note"], url=url)
    return url, _infer(row, row["title"], row["excerpt"], url=url)


def _editorial_domain(row, lookup):
    # An idea or finding can link to unrelated alternatives and counterexamples.
    # Use its own subject first, and coherent linked evidence for vague titles.
    title = row.get("name", "") or row["topic"]
    detail = row.get("target") or row.get("problem", "")
    subject = _infer(row, title, detail, row.get("topic", "") if row.get("name") else "")
    if subject != "未分类" or row.get("domain") == "未分类":
        return subject
    links = (ref if isinstance(ref, str) else ref[1] for ref in row.get("links", []))
    known = {_known(lookup, url) for url in links} - {None, "未分类"}
    return known.pop() if len(known) == 1 else subject


def labels(db, payload, *, root=None):
    """Domain defaults only for public save-to-experiment targets in this response."""
    lookup = store.domains_by_url(db, root=root)
    result = {}
    discovery = payload["discovery"]
    for kind, source in (("needs", payload), ("products", payload),
                         ("repos", discovery), ("income", discovery)):
        for row in source[kind]:
            if not row.get("private"):
                url, domain = _direct(row, kind, lookup)
                result.setdefault(url, domain)
    # Source rows win when an idea or finding cites their URL as its first link.
    for idea in payload["ideas"]:
        if idea.get("links") and not idea.get("private"):
            result.setdefault(idea["links"][0], _editorial_domain(idea, lookup))
    for review in payload["reviews"]:
        for item in review["items"]:
            if item["links"] and not item.get("private"):
                result.setdefault(item["links"][0][1], _editorial_domain(item, lookup))
    return result


def _daily(reviews, domain, lookup):
    for review in reviews:
        items = [item for item in review["items"] if _editorial_domain(item, lookup) == domain]
        if review.get("domain") == domain and len(items) == len(review["items"]):
            yield review
        elif items:
            # The original decision, sample totals and analysis apply to the
            # whole day. Quoting them beside a subset would change their scope.
            yield dict(date=review["date"], items=items,
                       decision=f"{domain} · 日报摘录 · {items[0]['topic']}",
                       coverage="当前只展示本领域条目。切换到「全部领域」可查看完整日报和采样范围。")


def project(db, payload, domain, *, root=None):
    """Filter before computing UI counts and scope the collection receipts separately."""
    if domain == "all":
        return payload
    if domain not in categories.DOMAINS:
        raise ValueError("invalid domain")
    lookup = store.domains_by_url(db, root=root)

    def select(kind, source=payload):
        return [r for r in source[kind]
                if not r.get("private") and _direct(r, kind, lookup)[1] == domain]

    discovery = payload["discovery"]
    repos = select("repos", discovery)
    scoped_discovery = dict(discovery, repos=repos, income=select("income", discovery))
    status = discovery.get("status", {})
    if "by_domain" in status:
        # A successful search in another scope must not clear this scope's failure.
        scoped_discovery["status"] = status["by_domain"].get(domain, {})
    products = select("products")
    names = {p["name"] for p in products}
    # Feedback changes may point to third-party review URLs. The product
    # name is the durable identity used by intel.load for all revisions.
    return dict(
        payload,
        sources=feeds.receipts(db, domain) if db is not None else payload.get("sources", []),
        leads=select("leads"),
        needs=select("needs"),
        products=products,
        changes=[r for r in payload["changes"] if r["name"] in names],
        ideas=[r for r in payload["ideas"] if _editorial_domain(r, lookup) == domain],
        discovery=scoped_discovery,
        repo_domain_ids=[r["id"] for r in repos],
        reviews=list(_daily(payload["reviews"], domain, lookup)),
        research=[r for r in payload["research"]
                  if _infer(r, r["title"], r["summary"] + " " + r.get("words", "")) == domain],
        # Weekly essays have no item boundaries. Weekly.vue still calculates
        # the seven-day chart and evidence list from the filtered needs.
        weekly=[],
    )
