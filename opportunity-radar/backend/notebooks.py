"""Private, local-only workbooks. Never include these in a report or model input."""
from datetime import date
import json
import re

from . import database, monitor
from .store.evidence import fingerprint

MAX_REQUEST = 12 * 1024 * 1024
# Leave room in a full restore request for its envelope and version numbers.
MAX_CONTENT = 10 * 1024 * 1024
EMPTY = {
    "experiments": [], "ideas": {}, "interviews": [], "outreach": {},
    "posts": {"selected": "", "drafts": []}, "replies": {}, "followup": [], "opportunities": {},
    "monitors": [],
}
PHASES = ("待调查", "验证中", "准备开发", "开发中", "推广中", "有成交", "已搁置")
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,160}")


class Conflict(Exception):
    """A more recent edit has already been saved."""


class TooLarge(Exception):
    """The combined notebooks must fit into a single recovery request."""


def _strings(row, *fields):
    return isinstance(row, dict) and all(isinstance(row.get(k), str) for k in fields)


def _positive(n):
    return type(n) is int and 0 < n < 2**53


def _rows(rows, valid):
    return (isinstance(rows, list) and all(isinstance(r, dict) and valid(r) for r in rows)
            and len({r["id"] for r in rows}) == len(rows))


def _link(row):
    return _strings(row, "id", "name") and IDENTIFIER.fullmatch(row["id"])


def _evidence(items):
    return isinstance(items, list) and all(
        _strings(x, "url", "title") and all(k not in x or _positive(x[k])
                                           for k in ("observation", "archivedObservation", "revision"))
        and all(k not in x or isinstance(x[k], str) for k in ("identity", "fingerprint"))
        for x in items)


def _bind_evidence(db, book, value):
    """A backup may reference a different database or a prior index.

    Only a matching stable identity AND matching content can give a local
    navigation target. Keep the original snapshot for manual verification.
    Resolve on read too, so records restored by older versions are safe.
    """
    if book not in ("experiments", "opportunities"):
        return value
    found = {}
    for row in (value if book == "experiments" else value.values()):
        for ref in row.get("evidence", []):
            prior = ref.get("observation") or ref.get("archivedObservation")
            if not prior:
                continue
            identity = ref.get("identity")
            if identity and identity not in found:
                item = db.execute("""
                    SELECT o.id, o.identity, e.* FROM observations o JOIN observation_evidence e
                    ON e.item_id=o.id AND e.revision=o.revision WHERE o.identity=?
                """, (identity,)).fetchone()
                found[identity] = (item["id"], item["revision"], fingerprint(item),
                                   item["url"], item["title"]) if item else None
            current = found.get(identity)
            if current and (ref.get("revision"), ref.get("fingerprint"), ref["url"], ref["title"]) == current[1:]:
                ref["observation"] = current[0]
                ref.pop("archivedObservation", None)
            else:
                ref.pop("observation", None)
                ref["archivedObservation"] = prior
    return value


def _experiment(row):
    return (_link(row) and _strings(row, "url") and row.get("phase") in PHASES
            and ("plan" not in row or _plan(row["plan"]))
            and all(isinstance(row.get(k, ""), str) for k in ("trial", "feedback", "channel", "sales", "domain", "origin"))
            and _evidence(row.get("evidence", [])) and _rows(row.get("opportunities", []), _link))


def _plan(plan):
    """Validate the optional manual results ledger. Old experiments have no plan."""
    def note(value, limit):
        return (isinstance(value, str) and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", value)
                and len(value.encode("utf-16-le")) <= 2 * limit)

    if (not isinstance(plan, dict) or plan.keys() - {"metric", "target", "due", "entries", "review"}
            or plan.get("metric") not in ("有效访谈人数", "确认损失人数", "实际试用人数", "接受试价人数", "实付订单数")
            or not _positive(plan.get("target")) or plan["target"] > 1000000
            or not _strings(plan, "due") or not _day(plan["due"]) or not isinstance(plan.get("entries"), list)):
        return False
    # Strict chronological order keeps each day's results unique, even after restore.
    last = ""
    for row in plan["entries"]:
        if (not _strings(row, "date") or len(row) != 3 or not _day(row["date"]) or row["date"] <= last
                or type(row.get("count")) is not int or not 0 <= row["count"] <= 1000000
                or not note(row.get("note"), 200)):
            return False
        last = row["date"]
    if "review" not in plan:
        return True
    review = plan["review"]
    return (_strings(review, "date") and len(review) == 3 and _day(review["date"]) and review["date"] >= last
            and review.get("decision") in ("继续验证", "调整方案", "停止验证")
            and note(review.get("note"), 800) and bool(re.search(r"[^\s\ufeff]", review["note"])))


def _monitor(row):
    # Names and read history belong only to the notebook, never to the query.
    seen = row.get("seen")
    query = {k: v for k, v in row.items() if k not in ("name", "seen")}
    return (monitor.valid_rule(query) and monitor.valid_text(row.get("name"), 60)
            and isinstance(seen, list) and len(seen) <= 3000
            and all(isinstance(s, str) and re.fullmatch(r"[0-9a-f]{64}", s) for s in seen)
            and len(set(seen)) == len(seen))


def _draft(row):
    if not _strings(row, "id", "title", "body", "community", "domain") or not row["id"]:
        return False
    if "published" not in row:
        return True
    sub = re.sub(r"^/?r/", "", row["community"].strip().lower())
    return (re.fullmatch(r"[a-z0-9_]{1,32}", sub) and _strings(row, "published") and
            re.fullmatch(r"https://www\.reddit\.com/r/" + sub + r"/comments/[a-z0-9]{1,32}/", row["published"]))


def _day(text):
    return date.fromisoformat(text).isoformat() == text and text >= "1900-01-01"


def _follow(row):
    limits = {"title": 60, "note": 800, "next": 200, "why": 200, "draft": 800}
    if not _strings(row, "id", "action", "noted", "due", *limits):
        return False
    action = row["action"]
    return (action in ("clarify", "deliver", "wait", "close", "stop") and 0 < len(row["id"]) < 70
            and _day(row["noted"]) and (not row["due"] or (action == "deliver" and _day(row["due"])))
            and row["title"].strip() and row["note"].strip() and (action in ("close", "stop") or row["next"].strip())
            and (not row["draft"] or action in ("clarify", "deliver"))
            and all(len(row[k].encode("utf-16-le")) <= limit * 2 and
                    not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", row[k]) for k, limit in limits.items()))


def _valid(book, value):
    """Validate known fields without dropping metadata from another client version."""
    if book == "experiments":
        return _rows(value, _experiment)
    if book == "interviews":
        return _rows(value, lambda r: _positive(r.get("id")) and _strings(r, "note") and
                     all(type(r.get(k, False)) is bool for k in ("qualified", "loss", "trial", "accepted")))
    if book == "followup":
        return _rows(value, _follow)
    if book == "monitors":
        return isinstance(value, list) and len(value) <= 30 and _rows(value, _monitor)
    if not isinstance(value, dict):
        return False
    if book == "posts":
        return _strings(value, "selected") and _rows(value.get("drafts"), _draft)
    if book == "ideas":
        return all(_strings(r, "stage", "note") for r in value.values())
    if book == "outreach":
        return all(isinstance(r, dict) and all(isinstance(r.get(k, ""), str)
                   for k in ("draft", "invite", "stage", "notes")) for r in value.values())
    if book == "replies":
        return all(isinstance(r, str) for r in value.values())
    if book == "opportunities":
        return all(_link(r) and key == r["id"] and _evidence(r.get("evidence")) and
                   isinstance(r.get("domain", ""), str) and type(r.get("custom", False)) is bool
                   for key, r in value.items())
    return False


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _read(db, previous):
    sql = ("SELECT book,previous_revision,previous_payload FROM private_notebooks WHERE previous_revision IS NOT NULL"
           if previous else "SELECT book,revision,payload FROM private_notebooks")
    entries = {}
    for book, rev, payload in db.execute(sql):
        if book not in EMPTY:
            continue
        value = json.loads(payload)
        if book in ("experiments", "opportunities", "monitors") and not _valid(book, value):
            raise ValueError("invalid stored notebook")
        entries[book] = dict(revision=rev, value=_bind_evidence(db, book, value))
    return entries


def _save(db, changes, restore):
    if not isinstance(changes, dict) or not changes or changes.keys() - EMPTY.keys():
        raise ValueError("invalid notebooks")
    updates = {}
    for book, entry in changes.items():
        if (not isinstance(entry, dict) or set(entry) != {"revision", "value"}
                or type(entry["revision"]) is not int or not 0 <= entry["revision"] < 2**53
                or not _valid(book, entry["value"])):
            raise ValueError("invalid entry")
        updates[book] = _encode(_bind_evidence(db, book, entry["value"]))

    # Serialize compare-and-swap with the subsequent writes, including when two
    # windows both see an empty notebook. A stale batch must not replace undo.
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = {name: rev for name, rev in db.execute("SELECT book,revision FROM private_notebooks")}
        if any(current.get(book, 0) != entry["revision"] for book, entry in changes.items()):
            raise Conflict()
        if restore:
            db.execute("UPDATE private_notebooks SET previous_revision=NULL, previous_payload=NULL "
                       "WHERE previous_revision IS NOT NULL")
        for book, payload in updates.items():
            if restore:
                # Missing books undo to their empty value. Never reset a live
                # revision to zero: old tabs must still fail their next write.
                db.execute("""
                    INSERT INTO private_notebooks(book, revision, payload, previous_revision, previous_payload)
                    VALUES(?,1,?,0,?) ON CONFLICT(book) DO UPDATE SET
                    previous_revision=revision, previous_payload=payload, revision=revision+1, payload=excluded.payload
                """, (book, payload, _encode(EMPTY[book])))
            else:
                db.execute("""
                    INSERT INTO private_notebooks(book, revision, payload)
                    VALUES(?,1,?) ON CONFLICT(book) DO UPDATE SET revision=revision+1, payload=excluded.payload
                """, (book, payload))
        if db.execute("SELECT sum(length(CAST(payload AS BLOB))) FROM private_notebooks").fetchone()[0] > MAX_CONTENT:
            raise TooLarge()
    return {book: entry["revision"] + 1 for book, entry in changes.items()}


def handle(root, data):
    action = data.get("action")
    with database.session(root) as db:
        if set(data) == {"action"} and action in ("read", "previous"):
            return {"entries": _read(db, action == "previous")}
        if set(data) == {"action", "changes"} and action in ("save", "restore"):
            return {"revisions": _save(db, data["changes"], action == "restore")}
    raise ValueError("invalid notebook operation")
