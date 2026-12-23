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

from ..ai.policy import AnalysisError, public_fields
from ..common import UTC, stamp
from . import categories, evidence

STAGES = ("pending", "watch", "research", "ignored")
AI_STATES = ("pending", "ready", "failed", "excluded")
REVIEWERS = ("user", "codex")


class RevisionConflict(Exception):
    """The evidence changed between reading the item and submitting a decision."""


def migrate(db):
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    # SQLite's CREATE VIEW IF NOT EXISTS leaves earlier SELECT definitions
    # intact. Refresh only the old projection, atomically with schema creation.
    columns = {r["name"] for r in db.execute("PRAGMA table_info(observation_current)")}
    if columns and not {"revision", "user_revision", "codex_revision"} <= columns:
        schema = "DROP VIEW IF EXISTS observation_current;\n" + schema
    with db:
        db.executescript("BEGIN;\n" + schema + "\nCOMMIT;")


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
            else:
                # Scouting dates track the sampling day, not publication. A
                # missing feed can leave only an older repository snapshot.
                repository = item.kind == "开源仓库"
                if repository and item.date < previous["date"]:
                    continue
                if previous[3:] == content and (repository or item.date == previous["date"]):
                    continue
                item_id, revision = previous["id"], previous["revision"] + 1
                db.execute("UPDATE observations SET revision=? WHERE id=?", (revision, item_id))
            db.execute("""
                INSERT INTO observation_evidence
                (item_id, revision, date, source, kind, url, title, excerpt, eligible, recorded_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (item_id, revision, item.date, *content, now))
    return added


def counts(db):
    stats = dict.fromkeys(("total", *STAGES, "ready", "failed"), 0)
    for stage, ai_status, n in db.execute("""
        SELECT stage, ai_status, count(*) FROM observation_current GROUP BY stage, ai_status
    """):
        stats["total"] += n
        stats[stage] += n
        if ai_status in ("ready", "failed"):
            stats[ai_status] += n
    return stats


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


_REVIEW_ROWS = " FROM observation_current JOIN (SELECT id,identity FROM observations) USING(id)"


def get_item(db, item_id, *, root=None):
    row = db.execute("SELECT *" + _REVIEW_ROWS + " WHERE id=?", (_positive(item_id),)).fetchone()
    if row is None:
        return None
    return categories.describe(_item(row), categories.descriptions(root).get(row["identity"], ""))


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
    return dict(id=item_id, evidence=evidence_rows, analyses=analyses, reviews=reviews)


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
    conditions, values = [], []
    if unreviewed_by is not None:
        if unreviewed_by not in REVIEWERS:
            raise ValueError("invalid reviewer")
        conditions.append(unreviewed_by + "_revision IS NOT revision")
    for column, value in (("stage", stage), ("source", source), ("ai_status", ai)):
        if value != "all":
            conditions.append(column + "=?")
            values.append(value)
    if domain != "all":
        # Apply the same local rules to the whole selection before counting and paging.
        db.create_function("radar_domain", 3, lambda identity, title, excerpt:
                           categories.classify(summaries.get(identity, ""), title, excerpt)[0])
        conditions.append("radar_domain(identity,title,excerpt)=?")
        values.append(domain)
    if q.strip():
        # Literal text search: '%' and '_' do not act as wildcard operators.
        db.create_function("radar_intro", 1, lambda identity: summaries.get(identity, ""))
        conditions.append("""
          instr(lower(title || ' ' || excerpt || ' ' || kind || ' ' || source || ' ' || url ||
            ' ' || coalesce(result,'') || ' ' || coalesce(user_note,'') || ' ' || coalesce(codex_note,'') ||
            ' ' || radar_intro(identity)),
            lower(?))>0
        """)
        values.append(q.strip())
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    total = db.execute("SELECT count(*)" + _REVIEW_ROWS + where, values).fetchone()[0]
    rows = db.execute("SELECT *" + _REVIEW_ROWS + where +
                      " ORDER BY date DESC,id DESC LIMIT ? OFFSET ?", (*values, size, (page - 1) * size))
    sources = db.execute("SELECT DISTINCT source FROM observation_current ORDER BY source")
    return {"total": total, "domains": list(categories.DOMAINS),
            "items": [categories.describe(_item(r), summaries.get(r["identity"], "")) for r in rows],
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


def claim_candidates(db, limit):
    """Prefer new material. Reserve one slot in larger batches for overdue retries."""
    _positive(limit, 2000)
    cutoff = stamp(datetime.now(UTC) - timedelta(days=1))
    pending = db.execute("""
        SELECT * FROM observation_current WHERE ai_status='pending'
        ORDER BY date DESC,id DESC LIMIT ?
    """, (limit,)).fetchall()
    retry_slots = max(int(limit > 1), limit - len(pending))
    retries = db.execute("""
        SELECT * FROM observation_current WHERE ai_status='failed' AND analyzed_at<=?
        ORDER BY analyzed_at,id LIMIT ?
    """, (cutoff, retry_slots)).fetchall()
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
