"""Read-only product snapshots and traceable links to local demand evidence."""
from collections import defaultdict
import re
import unicodedata
from urllib.parse import urlsplit

from . import _review_rows, categories, evidence, overview
from ..common import ROOT, check_url
from ..reports import intel


_FIELDS = "name group price feature url complaint review alternative".split()
_TRACKED = (("price", "价格"), ("feature", "功能"), ("complaint", "反馈"), ("alternative", "替代方案"))
_MAX_MATCHES = 40


def _check_link(url):
    parts = urlsplit(check_url(url))
    if parts.port == 0 or re.search(r'[\x00-\x1f\x7f]', url):
        raise ValueError("invalid product source")


def _archive(folder, day):
    if folder.is_symlink() or any(path.is_symlink() for path in folder.glob("*.jsonl")):
        raise ValueError("invalid product archive path")
    history = defaultdict(list)
    for item in intel.rows(folder, _FIELDS):
        if item["recorded"] > day:
            continue
        if (not item["name"].strip() or any(re.search(r"[\ud800-\udfff]", s) for s in item.values())
                or bool(item["review"]) != bool(item["complaint"].strip())):
            raise ValueError("invalid product snapshot")
        _check_link(item["url"])
        if item["review"]:
            _check_link(item["review"])
        versions = history[item["name"]]
        if versions and versions[-1]["recorded"] == item["recorded"]:
            raise ValueError("duplicate product snapshot")
        versions.append(item)
    return history


def _changes(versions):
    for old, new in zip(versions, versions[1:]):
        for field, label in _TRACKED:
            if old[field] != new[field]:
                link = "review" if field == "complaint" else "url"
                yield dict(name=new["name"], field=label, date=new["recorded"], old_date=old["recorded"],
                           old=old[field], new=new[field], old_url=old[link] or old["url"],
                           url=new[link] or new["url"])


def _normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _brand(name):
    # Common nouns such as "captions" need a product qualifier. A ledger entry
    # beginning with a named product followed by · is also an explicit attribution.
    word = _normalize(name)
    qualified = {
        "captions": r"captions\.ai|captions app",
        "premiere": r"adobe premiere|premiere pro",
        "runway": r"runwayml|runway (?:pro|gen-?\d+|standard|unlimited)",
    }
    term = qualified.get(word, re.escape(word))
    return re.compile(r"(?<!\w)(?:" + term + r")(?!\w)", re.ASCII)


def _repo(url, *, issue=False):
    parts = urlsplit(url)
    if parts.hostname not in ("github.com", "www.github.com"):
        return None
    tail = r"/(?:issues|discussions)/[0-9]+" if issue else ""
    match = re.fullmatch(r"/([\w.-]+/[\w.-]+)" + tail + r"/?", parts.path, re.ASCII)
    return match[1].casefold() if match else None


def _links(versions, candidates):
    product = versions[-1]
    brand = _brand(product["name"])
    attribution = "事实摘要 · " + _normalize(product["name"]) + " ·"
    reviews = {overview._url_key(p["review"]) for p in versions if p["review"]}
    sources = {overview._url_key(p["url"]) for p in versions}
    repo = _repo(product["url"])
    found = []
    for row, link, project, title, excerpt in candidates:
        if link in reviews:
            rank, reason = 4, "反馈来源链接一致"
        elif link in sources:
            rank, reason = 3, "产品来源链接一致"
        elif repo and repo == project:
            rank, reason = 2, "同一 GitHub 仓库"
        elif brand.search(title):
            rank, reason = 1, "标题提及产品名"
        elif brand.search(excerpt) or (row["kind"] == "需求证据" and excerpt.startswith(attribution)):
            rank, reason = 1, "摘录提及产品名"
        else:
            continue
        found.append((rank, row["date"], row["id"], reason, row))
    found.sort(reverse=True)
    return found


def read(db, today, domain="all", *, root=None, observation=None):
    if domain not in ("all", *categories.DOMAINS):
        raise ValueError("invalid comparison domain")
    if observation is not None and (type(observation) is not int or not 1 <= observation < 2**63):
        raise ValueError("invalid comparison observation")
    root = root or ROOT
    day = today.isoformat()
    history = _archive(root / "intel/products", day)
    indexed = {row["identity"]: dict(row) for row in db.execute("""
        SELECT id,identity,revision,date,source,kind,url,title,excerpt,domain,domain_source,stage
    """ + _review_rows(db, categories.descriptions(root)) + " WHERE kind='竞品记录' AND date<=?", (day,))}
    # Use the overview's URL winners before applying scope. Do not match on
    # private reviews, stock payment labels, generated summaries or inferred alternatives.
    candidates = [
        (row, overview._url_key(row["url"]), _repo(row["url"], issue=True),
         _normalize(row["title"]), _normalize(row["excerpt"].partition("\n费用证据 · ")[0]))
        for row in overview._candidates(db, "0001-01-01", day, root)
        if domain in ("all", row["domain"])
    ]
    products, changes, references = [], [], {}
    for versions in history.values():
        item = versions[-1]
        # The live archive can change before the index is refreshed. Rebuild
        # the exact same snapshot used at ingestion before exposing a review ID.
        snapshot, = evidence._snapshots({"products": [item]}, {})
        current = indexed.get(snapshot.identity)
        if current and current["stage"] == "ignored":
            continue
        same = current and evidence.fingerprint(current) == evidence.fingerprint(vars(snapshot))
        if same or (current and current["domain_source"] == "manual"):
            scope = current["domain"]
        else:
            scope = categories.automatic(snapshot.domain_hint, snapshot.title, snapshot.excerpt, snapshot.url)
        if domain not in ("all", scope):
            continue
        product = dict(item, domain=scope)
        if same:
            product["reference"] = overview._reference(dict(current, analysis=None))
        found = _links(versions, candidates)
        product.update(matches=[], match_total=len(found))
        shown = found[:_MAX_MATCHES]
        # Keep the selected review visible only if it is already a valid match
        # after filtering. Never fetch an arbitrary record to fill the last slot.
        if observation is not None:
            for index in range(_MAX_MATCHES, len(found)):
                if found[index][2] == observation:
                    shown[-1] = found[index]
                    break
        for _, _, key, reason, row in shown:
            product["matches"].append(dict(id=key, reason=reason))
            if key not in references:
                references[key] = overview._reference(row)
        products.append(product)
        changes.extend(_changes(versions))
    changes.sort(key=lambda change: change["date"], reverse=True)
    return dict(today=day, products=products, changes=changes, evidence=references)
