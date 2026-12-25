"""SQLite persistence for source material, automatic extracts and two reviewers.

The caller holds the pipeline lock between claim_candidates and save_analysis.
No transaction is kept open during model I/O. The input and each human decision
remain available regardless of extraction status or a new content revision.
"""
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sqlite3

from .. import domestic
from ..ai.policy import AnalysisError, public_fields
from ..common import UTC, stamp
from . import categories, evidence

STAGES = ("pending", "watch", "research", "ignored")
AI_STATES = ("pending", "ready", "failed", "excluded")
REVIEWERS = ("user", "codex")


class RevisionConflict(Exception):
    """The evidence changed between reading the item and submitting a decision."""


def migrate(db, *, root=None):
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    # SQLite's CREATE VIEW IF NOT EXISTS leaves earlier SELECT definitions
    # intact. Refresh only the old projection, atomically with schema creation.
    columns = {r["name"] for r in db.execute("PRAGMA table_info(observation_current)")}
    if columns and not {"revision", "user_revision", "codex_revision"} <= columns:
        schema = "DROP VIEW IF EXISTS observation_current;\n" + schema
    with db:
        db.executescript("BEGIN;\n" + schema)
        domestic.schema(db)
        # Backfill the latest version exactly once, including observations which
        # are no longer present in the current feeds. Roll back DDL on failure.
        summaries = categories.descriptions(root)
        missing = db.execute("""
            SELECT o.id, o.identity, e.title, e.excerpt, e.url
            FROM observations o JOIN observation_evidence e
              ON e.item_id=o.id AND e.revision=o.revision
            WHERE NOT EXISTS (SELECT 1 FROM observation_domains d WHERE d.item_id=o.id)
        """)
        db.executemany("INSERT INTO observation_domains(item_id, automatic) VALUES (?,?)",
                       ((r["id"], categories.automatic(summaries.get(r["identity"], ""),
                                                       r["title"], r["excerpt"], r["url"])) for r in missing))


def _eligible(item):
    if not item.eligible:
        return False
    try:
        public_fields(vars(item))
    except AnalysisError:
        return False
    return True


def sync(db, ledger, discovery):
    """Index all retained evidence without erasing records absent from today's feed."""
    now = stamp(datetime.now(UTC))
    added = 0
    with db:
        for item in evidence.rows(db, ledger, discovery):
            content = (item.source, item.kind, item.url, item.title, item.excerpt, _eligible(item))
            previous = db.execute("""
                SELECT o.id, o.revision, e.date, e.source, e.kind, e.url, e.title, e.excerpt, e.eligible
                FROM observations o JOIN observation_evidence e
                  ON o.id=e.item_id AND o.revision=e.revision
                WHERE o.identity=?
            """, (item.identity,)).fetchone()
            if previous is None:
                result = db.execute("INSERT INTO observations(identity,revision) VALUES (?,1)", (item.identity,))
                item_id, revision = result.lastrowid, 1
                added += 1
                changed = True
            else:
                # Scouting dates track the sampling day, not publication. A
                # missing feed can leave only an older repository snapshot.
                repository = item.kind == "开源仓库"
                if repository and item.date < previous["date"]:
                    continue
                prior = previous[3:]
                if item.source in domestic.PLATFORMS and item.identity.startswith("lead:"):
                    # Before sampling was separate, the last line included volatile counters.
                    prior = (*prior[:4], previous["excerpt"].partition("\n\n采集记录 · ")[0], prior[-1])
                changed = prior != content or (not repository and item.date != previous["date"])
                item_id = previous["id"]
            # A revised Chinese introduction or classifier may change only the
            # automatic classification. Never enqueue new analysis for that.
            automatic = categories.automatic(item.domain_hint, item.title, item.excerpt, item.url)
            db.execute("""
                INSERT INTO observation_domains(item_id, automatic) VALUES (?, ?)
                ON CONFLICT(item_id) DO UPDATE SET automatic=excluded.automatic
                WHERE automatic<>excluded.automatic
            """, (item_id, automatic))
            if not changed:
                continue
            if previous is not None:
                revision = previous["revision"] + 1
                db.execute("UPDATE observations SET revision=? WHERE id=?", (revision, item_id))
            db.execute("""
                INSERT INTO observation_evidence
                (item_id, revision, date, source, kind, url, title, excerpt, eligible, recorded_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (item_id, revision, item.date, *content, now))
    return added


def _stats(rows):
    stats = dict.fromkeys(("total", *STAGES, "ready", "failed"), 0)
    for stage, ai_status, n in rows:
        stats["total"] += n
        stats[stage] += n
        if ai_status in ("ready", "failed"):
            stats[ai_status] += n
    return stats


def counts(db):
    return _stats(db.execute("""
        SELECT stage, ai_status, count(*) FROM observation_current JOIN observations o USING(id)
        WHERE NOT EXISTS (SELECT 1 FROM domestic_inactive WHERE identity=o.identity)
        GROUP BY stage, ai_status
    """))


def _item(row):
    item = {k: row[k] for k in ("id", "revision", "title", "excerpt", "url", "source", "kind", "date", "ai_status")}
    item["analysis"] = json.loads(row["result"]) if row["result"] else None
    item["reviews"] = {
        r: {k: row[r + "_" + k] for k in ("revision", "stage", "note", "updated_at")}
        for r in REVIEWERS if row[r + "_stage"] is not None
    }
    return item


def _positive(value, maximum=2**63 - 1):
    if type(value) is not int or not (1 <= value <= maximum):
        raise ValueError("positive integer out of range")
    return value


def _assignments(db, summaries):
    # Newly curated Chinese descriptions can appear between index runs. Keep
    # the read path read-only, and keep manual assignments above both sources.
    auto = "d.automatic"
    if summaries:
        hints = {key: categories.classify(text, "", "")[0] for key, text in summaries.items()}
        db.create_function("radar_hint", 1, hints.get)
        auto = "NULLIF(radar_hint(o.identity), '未分类'), d.automatic"
    return f"""
        SELECT o.id, o.identity, s.content_key AS domestic_key, s.url AS current_url,
               l.excerpt AS current_excerpt, COALESCE(d.manual, {auto}) AS domain,
               CASE WHEN d.manual IS NULL THEN 'auto' ELSE 'manual' END AS domain_source
        FROM observations o JOIN observation_domains d ON d.item_id=o.id
        LEFT JOIN domestic_sources s ON o.identity LIKE 'lead:%' AND s.lead_url=substr(o.identity,6)
        LEFT JOIN leads l ON l.url=s.lead_url
        WHERE NOT EXISTS (SELECT 1 FROM domestic_inactive WHERE identity=o.identity)
    """


def _review_rows(db, summaries):
    return " FROM observation_current JOIN (" + _assignments(db, summaries) + ") USING(id)"


def domains_by_url(db, *, root=None):
    """Shared evidence URLs prefer manual, then classified, then newer entries."""
    assignments = _assignments(db, categories.descriptions(root))
    return dict(db.execute(f"""
        SELECT coalesce(a.current_url,e.url), domain FROM ({assignments}) a
        JOIN observations o ON o.id=a.id
        JOIN observation_evidence e ON e.item_id=o.id AND e.revision=o.revision
        ORDER BY domain_source='manual', domain<>'未分类', e.date, o.id
    """))


def domain_counts(db, *, root=None):
    assignments = _assignments(db, categories.descriptions(root))
    result = dict.fromkeys(categories.DOMAINS, 0)
    result.update(db.execute(f"SELECT domain, count(*) FROM ({assignments}) GROUP BY domain"))
    return result


def _describe(db, row, summaries):
    item = _item(row)
    if row["domestic_key"]:
        item.update(url=row["current_url"], excerpt=row["current_excerpt"],
                    domestic=domestic.details(db, row["domestic_key"]))
    result = categories.describe(item, summaries.get(row["identity"], ""))
    result.update(domain=row["domain"], domain_source=row["domain_source"])
    return result


def get_item(db, item_id, *, root=None):
    summaries = categories.descriptions(root)
    row = db.execute("SELECT *" + _review_rows(db, summaries) + " WHERE id=?", (_positive(item_id),)).fetchone()
    if row is None:
        return None
    return _describe(db, row, summaries)


def set_domain(db, item_id, domain, revision, *, root=None):
    """Set or clear the override only if the displayed evidence is still current."""
    if domain not in ("", *categories.DOMAINS):
        raise ValueError("invalid domain")
    with db:
        result = db.execute("""
            UPDATE observation_domains SET manual=?
            WHERE item_id=(SELECT id FROM observations WHERE id=? AND revision=?)
        """, (domain or None, _positive(item_id), _positive(revision)))
        if not result.rowcount:
            if db.execute("SELECT 1 FROM observations WHERE id=?", (item_id,)).fetchone():
                raise RevisionConflict("observation changed since it was opened")
            raise LookupError("unknown observation")
        return get_item(db, item_id, root=root)


def history(db, item_id):
    """Read local evidence and decisions, newest first in each timeline."""
    evidence_rows = [dict(row) for row in db.execute("""
        SELECT revision, date, source, kind, url, title, excerpt, eligible, recorded_at
        FROM observation_evidence WHERE item_id=? ORDER BY revision DESC
    """, (_positive(item_id),))]
    if not evidence_rows:
        raise LookupError("unknown observation")
    analyses = [dict(row) for row in db.execute("""
        SELECT revision, model, version, result, error, created_at
        FROM observation_analyses WHERE item_id=? ORDER BY id DESC
    """, (item_id,))]
    for analysis in analyses:
        if analysis["result"] is not None:
            analysis["result"] = json.loads(analysis["result"])
    reviews = [dict(row) for row in db.execute("""
        SELECT revision, reviewer, stage, note, updated_at
        FROM observation_reviews WHERE item_id=? ORDER BY id DESC
    """, (item_id,))]
    result = dict(id=item_id, evidence=evidence_rows, analyses=analyses, reviews=reviews)
    key = db.execute("""SELECT s.content_key FROM domestic_sources s JOIN observations o
                        ON o.identity='lead:' || s.lead_url WHERE o.id=?""", (item_id,)).fetchone()
    if key:
        result["domestic"] = domestic.details(db, key[0], limit=-1)
    return result


def list_items(db, stage="all", source="all", q="", ai="all", page=1, size=30,
               *, unreviewed_by=None, domain="all", root=None):
    if stage not in ("all", *STAGES) or ai not in ("all", *AI_STATES):
        raise ValueError("invalid filter")
    if not isinstance(q, str) or not isinstance(source, str) or len(q) > 500 or len(source) > 100:
        raise ValueError("invalid search")
    _positive(page, 2**31 - 1)
    _positive(size, 100)
    if domain not in ("all", *categories.DOMAINS):
        raise ValueError("invalid domain")
    summaries = categories.descriptions(root)
    review_rows = _review_rows(db, summaries)
    conditions, values = [], []
    if unreviewed_by is not None:
        if unreviewed_by not in REVIEWERS:
            raise ValueError("invalid reviewer")
        conditions.append(unreviewed_by + "_revision IS NOT revision")
    for column, value in (("stage", stage), ("source", source), ("ai_status", ai), ("domain", domain)):
        if value != "all":
            conditions.append(column + "=?")
            values.append(value)
    if q.strip():
        # Literal text search: '%' and '_' do not act as wildcard operators.
        db.create_function("radar_intro", 1, lambda identity: summaries.get(identity, ""))
        conditions.append("""
          instr(lower(title || ' ' || coalesce(current_excerpt,excerpt) || ' ' || kind || ' ' || source ||
            ' ' || coalesce(current_url,url) ||
            ' ' || coalesce(result,'') || ' ' || coalesce(user_note,'') || ' ' || coalesce(codex_note,'') ||
            ' ' || radar_intro(identity)),
            lower(?))>0
        """)
        values.append(q.strip())
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    groups = db.execute("SELECT domain, stage, ai_status, count(*)" + review_rows +
                        " GROUP BY domain, stage, ai_status").fetchall()
    totals = dict.fromkeys(categories.DOMAINS, 0)
    for group, _, _, n in groups:
        totals[group] += n
    stages = _stats(r[1:] for r in groups if domain == "all" or r["domain"] == domain)
    total = db.execute("SELECT count(*)" + review_rows + where, values).fetchone()[0]
    rows = db.execute("SELECT *" + review_rows + where +
                      " ORDER BY date DESC,id DESC LIMIT ? OFFSET ?", (*values, size, (page - 1) * size))
    sources = db.execute("SELECT DISTINCT source FROM observation_current ORDER BY source")
    return {"total": total, "domains": list(categories.DOMAINS), "domain_counts": totals, "stage_counts": stages,
            "items": [_describe(db, r, summaries) for r in rows],
            "sources": [s[0] for s in sources]}


def review(db, item_id, reviewer, stage, note, revision=None, *, root=None):
    """Atomically bind a decision to the observed version. Legacy callers may omit it."""
    if reviewer not in REVIEWERS or stage not in STAGES:
        raise ValueError("invalid reviewer or stage")
    if not isinstance(note, str) or len(note) > 2000 or "\0" in note:
        raise ValueError("invalid review note")
    params = (reviewer, stage, note, stamp(datetime.now(UTC)), _positive(item_id))
    sql = """
        INSERT INTO observation_reviews (item_id, revision, reviewer, stage, note, updated_at)
        SELECT id, revision, ?, ?, ?, ? FROM observations WHERE id=?"""
    if revision is not None:
        sql += " AND revision=?"
        params += (_positive(revision),)
    with db:
        if not db.execute(sql, params).rowcount:
            if db.execute("SELECT 1 FROM observations WHERE id=?", (item_id,)).fetchone():
                raise RevisionConflict("observation changed since it was opened")
            raise LookupError("unknown observation")
        return get_item(db, item_id, root=root)


def claim_candidates(db, limit, *, domain="all", root=None):
    """Prefer new material. Reserve one slot in larger batches for overdue retries."""
    _positive(limit, 2000)
    cutoff = stamp(datetime.now(UTC) - timedelta(days=1))
    rows, clause, args = " FROM observation_current", "", ()
    if domain != "all":
        rows = _review_rows(db, categories.descriptions(root))
        clause, args = " AND domain=?", (domain,)
    pending = db.execute(f"""
        SELECT *{rows} WHERE ai_status='pending'{clause}
        ORDER BY date DESC,id DESC LIMIT ?
    """, (*args, limit)).fetchall()
    retry_slots = max(int(limit > 1), limit - len(pending))
    retries = db.execute(f"""
        SELECT *{rows} WHERE ai_status='failed' AND analyzed_at<=?{clause}
        ORDER BY analyzed_at,id LIMIT ?
    """, (cutoff, *args, retry_slots)).fetchall()
    return [_item(r) for r in pending[:limit - len(retries)] + retries]


def _serialize_analysis(result):
    fields = {"summary", "scenario", "problem", "alternative", "payment"}
    if (not isinstance(result, dict) or set(result) != fields | {"tags"}
            or not all(isinstance(result[k], str) for k in fields)
            or not isinstance(result["tags"], list)
            or not all(isinstance(t, str) for t in result["tags"])):
        raise ValueError("invalid analysis")
    return json.dumps(result, ensure_ascii=False)


def save_analysis(db, item_id, model, version, result=None, error=None):
    if not all(isinstance(v, str) and v.strip() and len(v) <= 100 for v in (model, version)):
        raise ValueError("invalid model metadata")
    if (result is None) == (error is None):
        raise ValueError("expected one result or error code")
    if error is not None and (not isinstance(error, str) or not re.fullmatch(r"[\w.-]{1,80}", error, re.ASCII)):
        raise ValueError("invalid error code")
    serialized = _serialize_analysis(result) if result is not None else None
    with db:
        row = db.execute("SELECT revision,ai_status FROM observation_current WHERE id=?",
                         (_positive(item_id),)).fetchone()
        if not row:
            raise LookupError("unknown observation")
        if row["ai_status"] == "excluded":
            raise ValueError("source not eligible for model extraction")
        if row["ai_status"] == "ready" and error:
            return  # A transient error cannot displace a valid draft.
        db.execute("""
            INSERT INTO observation_analyses
              (item_id, revision, model, version, result, error, created_at)
            VALUES (?,?,?,?,?,?,?)
        """, (item_id, row["revision"], model, version, serialized, error, stamp(datetime.now(UTC))))
