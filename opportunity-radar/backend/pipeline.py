"""Single entry point for scheduled work, manual refresh and offline reindexing."""
from datetime import datetime
import threading

from . import ai, collection, config, database, domestic, store
from .collectors import feeds, scout
from .collectors.domain_queries import COLLECTION_DOMAINS
from .common import ROOT, TZ, UTC, check_url, run_lock, stamp
from .reports import intel, snapshot


def _now():
    return stamp(datetime.now(UTC))


def runs(db, limit=40):
    return [dict(row) for row in db.execute(
        "SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT ?", (limit,))]


def status(db, root=ROOT):
    try:
        domain = collection.load(root)["domain"]
    except (ValueError, OSError, RecursionError):
        domain = "invalid"
    recent = runs(db, 1)
    sources = [dict(row) for row in db.execute("""
        SELECT source,started,ok,added FROM runs WHERE id IN (
          SELECT max(id) FROM runs GROUP BY source) ORDER BY source""")]
    for source in sources:
        source["ok"] = bool(source["ok"])
    return dict(today=datetime.now(TZ).date().isoformat(), focus_domain=domain,
                ai=config.load_provider(root).public(),
                counts=store.counts(db), sources=sources,
                running=bool(recent and recent[0]["status"] == "running"),
                last_run=recent[0] if recent else None)


def _recover(db):
    # Only call while holding the process-wide file lock.
    with db:
        db.execute("""UPDATE pipeline_runs SET finished=?,status='error',
                      summary='上次进程中断，已入库的资料仍可审阅'
                      WHERE status='running'""", (_now(),))


def _index(db, root, now, finalize):
    day = now.astimezone(TZ).date()
    ledger = intel.load(root / "intel", day, check_url)
    discovery = scout.load(root, day, check_url)
    added = store.sync(db, ledger, discovery)
    snapshot.render(db, now, root, finalize=finalize, ledger=ledger, discovery=discovery)
    return added


def _collect(db, root, days, sources, domain):
    before = db.execute("SELECT coalesce(max(id),0) FROM runs").fetchone()[0]
    feeds.collect(db, datetime.now(UTC), days, domain=domain, sources=sources)
    discovery = feeds.refresh_scout(datetime.now(UTC), root, domain=domain) if "GitHub" in sources else None
    rows = db.execute("SELECT source,ok,added FROM runs WHERE id>?", (before,)).fetchall()
    return dict(added=sum(r["added"] for r in rows), discovery=discovery,
                failed=[r["source"] for r in rows if not r["ok"]])


def _analyze(db, limit, job_id, provider, domain, root):
    """Never let the adapter see saved notes, outbound links or private ledger data."""
    ready = failed = 0
    stop = ""
    for item in store.claim_candidates(db, limit, domain=domain, root=root):
        fields = {k: item[k] for k in ("source", "kind", "title", "excerpt")}
        try:
            result = ai.analyze(fields, provider=provider)
        except ai.AnalysisError as exc:
            store.save_analysis(db, item["id"], provider.model, ai.VERSION, error=exc.code)
            failed += 1
            if exc.stop_batch:
                stop = f"（本批暂停 · {exc.code}）"
                break
        else:
            store.save_analysis(db, item["id"], provider.model, ai.VERSION, result=result)
            ready += 1
        with db:
            db.execute("UPDATE pipeline_runs SET summary=? WHERE id=?",
                       (f"正在初筛，完成 {ready} 条，失败 {failed} 条", job_id))
    return f"初筛完成 {ready} 条，失败 {failed} 条{stop}", bool(failed)


def _work(db, job_id, root, action, settings, use_ai, indexed, records=None):
    result, parts, partial = {}, [], False
    if action in ("collect", "analyze"):
        domain = settings["domain"]
        parts.append("全部领域" if domain == "all" else domain)
    if action == "ingest":
        # Commit the raw hand-off, receipts and observations together in store.sync.
        # execute() rolls back on input/ledger errors before sync begins.
        db.execute("BEGIN IMMEDIATE")
        imported = domestic.ingest(db, records or [], datetime.now(UTC))
        parts.append("国内信源")
        for platform, count in imported.items():
            if count["examined"]:
                parts.append(f"{platform} {count['examined']} 条 · 新增 {count['added']}")
    if action == "collect":
        days = settings["days"]
        result = _collect(db, root, days, settings["sources"], domain)
        parts.append(f"近 {days} 天 · " + "、".join(settings["sources"]))
        parts.append(f"新增原始线索 {result['added']} 条")
        sample = result["discovery"]
        if sample:
            parts.append(f"仓库采样 {sample['sampled']} 个，抽查 {sample['checked']} 个")
        if result["failed"]:
            parts.append("采集失败 · " + "、".join(result["failed"]))
            partial = True
        if sample and sample["problems"]:
            parts.append("开源观察更新不完整")
            partial = True

    if action != "analyze":
        added = _index(db, root, datetime.now(UTC), action == "render")
        parts.append(f"新增观察 {added} 条")
        if indexed:
            indexed(result.copy())

    if action in ("collect", "analyze"):
        if not use_ai:
            parts.append("已跳过初筛")
        elif not (provider := config.load_provider(root)).configured:
            parts.append("模型初筛未启用，保留待初筛资料")
            partial |= action == "analyze"
        else:
            note, failures = _analyze(db, settings["limit"], job_id, provider, domain, root)
            parts.append(note)
            partial |= failures

    result.update(status="partial" if partial else "ok", summary=" · ".join(parts))
    return result


def execute(action, root=ROOT, *, days=None, limit=None, use_ai=True, started=None, indexed=None,
            domain=None, records=None):
    """Persist each phase independently. No DB transaction spans a network request."""
    if action not in ("collect", "analyze", "index", "render", "ingest"):
        raise ValueError("unknown action")
    if action == "ingest" and not records:
        raise ValueError("没有可导入的记录")
    if domain is not None and (action != "collect" or domain not in COLLECTION_DOMAINS):
        raise ValueError("invalid collection domain")
    with run_lock(root):
        settings = None
        if action in ("collect", "analyze"):
            settings = collection.load(root)
            if domain is not None:
                settings["domain"] = domain
            if days is not None:
                settings["days"] = days
            if limit is not None:
                settings["limit"] = limit
            collection.validate(settings)
        database.initialize(root)
        with database.session(root) as db:
            _recover(db)
            with db:
                job_id = db.execute("""INSERT INTO pipeline_runs(started,action,status,summary)
                    VALUES (?,?,'running','任务进行中')""",
                    (_now(), "index" if action == "render" else action)).lastrowid
            if started:
                started(job_id)
            try:
                result = _work(db, job_id, root, action, settings, use_ai, indexed, records=records)
            except BaseException as exc:
                db.rollback()
                with db:
                    db.execute("""UPDATE pipeline_runs SET finished=?,status='error',summary=?
                                  WHERE id=?""", (_now(), f"任务中断 · {type(exc).__name__}", job_id))
                raise
            with db:
                db.execute("UPDATE pipeline_runs SET finished=?,status=?,summary=? WHERE id=?",
                           (_now(), result["status"], result["summary"], job_id))
            return result


def start(action, root=ROOT, *, wait_for_index=False, domain=None):
    """Wait only for the lock and durable receipt, never for external requests."""
    from concurrent.futures import Future
    if wait_for_index and action != "collect":
        raise ValueError("only collect yields a snapshot")
    accepted = Future()
    indexed = Future() if wait_for_index else None

    def worker():
        try:
            execute(action, root, domain=domain, started=accepted.set_result,
                    indexed=indexed.set_result if indexed else None)
        except Exception as exc:
            if not accepted.done():
                accepted.set_exception(exc)
            elif indexed and not indexed.done():
                indexed.set_exception(exc)
            # After acknowledgement, errors are reported via the persisted receipt.

    threading.Thread(target=worker, name="radar-" + action, daemon=True).start()
    job_id = accepted.result()
    return indexed or job_id


def initialize(root=ROOT):
    """Startup is offline. A fresh clone needs its first index before serving."""
    with run_lock(root):
        database.initialize(root)
        with database.session(root) as db:
            _recover(db)
            first = (not runs(db, 1) or not (root / "reports/index.html").is_file())
    if first:
        execute("index", root)
