"""Local read-only diagnostics for feed attempts. Never expose raw error text."""
import re

from . import collection
from .collectors import forums
from .collectors.domain_queries import COLLECTION_DOMAINS


def _diagnosis(row):
    # Recognize only markers written by collectors.sources. Numbers after
    # filtering cannot tell us whether an upstream result page was cut short.
    detail = row["detail"] if isinstance(row["detail"], str) else ""
    if row["source"] in forums.FORUMS:
        info = forums.diagnosis(detail)
        if info:
            return info
    result = {}
    if row["ok"]:
        if row["source"] == "Product Hunt":
            if detail == "最新 Atom 列表，仅作竞品线索 · 截断至 100 条":
                result["truncated"] = True
        else:
            sample = re.fullmatch(r"(.+?) · [1-9][0-9]* 组抽样 · 可能截断 (.+)", detail)
            if sample and (sample[1] in COLLECTION_DOMAINS[1:]
                           or re.fullmatch(r"[1-9][0-9]* 个领域", sample[1])):
                names = sample[2].split("、")
                result["limited"] = [name for name in COLLECTION_DOMAINS[1:] if name in names]
        return result

    partial = re.fullmatch(r"(.+?) · (.+?)，已完成 ([0-9]{1,3})/([0-9]{1,3}) 组，保留已取资料", detail)
    if partial and partial[1] in COLLECTION_DOMAINS[1:]:
        detail = partial[2]
        if int(partial[3]) < int(partial[4]):
            result.update(interrupted=partial[1], completed=int(partial[3]), planned=int(partial[4]))
    if re.fullmatch(r"HTTP [45][0-9]{2}", detail):
        result["failure"] = detail
    elif detail in ("TimeoutError", "URLError", "ConnectionError", "ValueError", "JSONDecodeError"):
        result["failure"] = detail
    return result


def _latest(db):
    # Older databases without run_scopes still have useful global receipts.
    scoped = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='run_scopes'").fetchone()
    scope = "s.domain" if scoped else "NULL"
    join = "LEFT JOIN run_scopes s ON s.run_id=r.id" if scoped else ""
    # Reduce history to at most two rows per (source, domain) before projecting
    # all-domain receipts onto the seven individual collection domains.
    return db.execute(f"""
        WITH pairs AS (
            SELECT max(r.id) AS attempt, max(CASE WHEN r.ok THEN r.id END) AS success
            FROM runs r {join} GROUP BY r.source, {scope}
        )
        SELECT r.id, r.source, r.started, r.ok, r.added, r.examined, r.detail, {scope} AS domain
        FROM runs r {join}
        WHERE r.id IN (SELECT attempt FROM pairs UNION SELECT success FROM pairs)
        ORDER BY r.id DESC""")


def read(db, root):
    options = collection.options()
    try:
        enabled = collection.load(root)["sources"]
    except (ValueError, OSError, RecursionError):
        enabled = None  # Never infer missing enabled providers from a damaged configuration.

    scopes = {name: {} for name in ("latest", *COLLECTION_DOMAINS)}
    for row in _latest(db):
        source = row["source"]
        if source not in options["available"]:
            continue
        domain = row["domain"] if row["domain"] in COLLECTION_DOMAINS else None
        targets = COLLECTION_DOMAINS if domain == "all" else ((domain,) if domain else ())
        for scope in ("latest", *targets):
            if scope != "latest" and not forums.applies(source, scope):
                continue
            by_source = scopes[scope]
            if source not in by_source:
                by_source[source] = dict(domain=domain, started=row["started"], ok=bool(row["ok"]),
                                         examined=row["examined"], added=row["added"],
                                         last_success=None, success_domain=None, **_diagnosis(row))
            attempt = by_source[source]
            if row["ok"] and attempt["last_success"] is None:
                attempt.update(last_success=row["started"], success_domain=domain)
    return dict(enabled=enabled, scopes=scopes, **options)
