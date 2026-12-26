"""Strict, same-origin loopback API. No arbitrary commands or caller-supplied paths."""
import json
import re
import sqlite3
import threading
import time
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

from .. import ai, collection, coverage, database, handoff, monitor, notebooks, pipeline, repo_cases, store, watches
from ..collectors import forums, public_queries
from ..collectors.domain_queries import COLLECTION_DOMAINS
from ..common import TZ, UTC
from ..reports import domains, snapshot
from ..store.categories import DOMAINS
from ..store import comparison, overview
from . import model_settings

REVIEW_PATH = re.compile(r"/api/observations/([1-9][0-9]{0,18})/review")
DOMAIN_PATH = re.compile(r"/api/observations/([1-9][0-9]{0,18})/domain")
START_LOCK = threading.Lock()


def _error(message, code=400):
    return code, {"error": message}


def _case_feed(root, data):
    if not data["items"]:
        return data
    with database.session(root) as db:
        lookup = store.domains_by_url(db, root=root)
    return {"items": [dict(row, domain=domains.domain_for_repo(row, lookup)) for row in data["items"]]}


def get(root, path):
    url = urlsplit(path)
    if url.path in ("/api/outreach", "/api/repo-cases") and path != url.path:
        return _error("接口不存在", 404)
    if path == "/api/settings/collection":
        try:
            settings = collection.load(root)
        except collection.InvalidSettings:
            settings = dict(collection.defaults(), invalid=True)
        except OSError:
            return _error("无法读取采集设置，请检查文件权限。", 503)
        return 200, dict(settings, domains=COLLECTION_DOMAINS, **collection.options())
    if path == "/api/outreach":
        try:
            return 200, handoff.feed(root)
        except (ValueError, OSError, LookupError, RecursionError, TypeError, OverflowError, AttributeError):
            return _error("无法核对已回复的讨论，请检查本机待回复清单。", 503)
    if path == "/api/repo-cases":
        try:
            return 200, _case_feed(root, repo_cases.feed(root))
        except (ValueError, OSError, LookupError, RecursionError, TypeError, sqlite3.Error):
            return _error("无法读取本机开源案例，请检查记录文件", 503)
    if path in ("/api/replies", "/api/replies/summary"):
        try:
            return 200, watches.inbox(root, summary=path.endswith("/summary"))
        except OSError:
            return _error("无法读取本机回复记录，请检查目录权限", 503)
    try:
        with database.session(root) as db:
            if path == "/api/status":
                db.execute("BEGIN")
                return 200, dict(pipeline.status(db, root), domain_counts=store.domain_counts(db, root=root))
            if path == "/api/runs":
                db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN")
                return 200, {"items": pipeline.runs(db), "coverage": coverage.read(db, root)}
            if url.path == "/api/comparison":
                query = parse_qs(url.query, keep_blank_values=True, max_num_fields=2, strict_parsing=True) if url.query else {}
                if set(query) - {"domain", "observation"} or any(len(v) != 1 for v in query.values()):
                    return _error("竞品对照筛选参数无效")
                domain = query.get("domain", ["all"])[0]
                if domain not in ("all", *DOMAINS):
                    return _error("竞品对照领域无效")
                target = query.get("observation", [None])[0]
                if target is not None and (not re.fullmatch(r"[1-9][0-9]{0,18}", target) or int(target) >= 2**63):
                    return _error("竞品对照观察编号无效")
                try:
                    db.execute("PRAGMA query_only=ON")
                    db.execute("BEGIN")
                    return 200, comparison.read(db, datetime.now(TZ).date(), domain, root=root,
                                                observation=int(target) if target else None)
                except (OSError, ValueError, LookupError, RecursionError, TypeError):
                    return _error("无法读取竞品资料，请检查本机快照。", 503)
            if url.path == "/api/overview":
                query = parse_qs(url.query, keep_blank_values=True, max_num_fields=2, strict_parsing=True) if url.query else {}
                if set(query) - {"domain", "days"} or any(len(v) != 1 for v in query.values()):
                    return _error("总览筛选参数无效")
                days = query.get("days", ["30"])[0]
                if days not in ("7", "30", "90"):
                    return _error("请选择近 7、30 或 90 天")
                db.execute("BEGIN")
                return 200, overview.read(db, datetime.now(TZ).date(), query.get("domain", ["all"])[0],
                                          int(days), root=root)
            if url.path == "/api/workspace":
                query = parse_qs(url.query, keep_blank_values=True, max_num_fields=1, strict_parsing=True) if url.query else {}
                domain = query.get("domain", ["all"])[0]
                if set(query) - {"domain"}:
                    return _error("接口不存在", 404)
                if domain not in ("all", *DOMAINS):
                    return _error("未知的领域或查询参数")
                try:
                    db.execute("BEGIN")
                    data = snapshot.workspace(db, datetime.now(UTC), root)
                    if query:
                        data["forum_sources"] = list(forums.FORUMS)
                    if domain == "all":
                        if query:
                            data["experiment_domains"] = domains.labels(db, data, root=root)
                        return 200, data
                    scoped = domains.project(db, data, domain, root=root)
                    # The one connected product has no metrics or outreach in other domains.
                    if domain != "视频与剪辑":
                        scoped.update(validation=None, cases=[], outreach=[])
                    return 200, scoped
                except (OSError, ValueError, TypeError, LookupError, AttributeError, RecursionError):
                    return _error("研究资料暂时无法读取，请检查最近的归档文件", 503)
            match = re.fullmatch(r"/api/observations/([1-9][0-9]{0,18})", path)
            if match:
                item = store.get_item(db, int(match[1]), root=root)
                return (200, item) if item else _error("未找到这条观察", 404)
            if url.path == "/api/observations":
                fields = parse_qs(url.query, keep_blank_values=True, max_num_fields=7)
                if set(fields) - {"stage", "source", "domain", "ai", "q", "page", "size"}:
                    return _error("查询参数无效")
                if any(len(values) != 1 for values in fields.values()):
                    return _error("请勿重复传递参数")
                params = {k: int(v[0]) if k in ("page", "size") else v[0]
                          for k, v in fields.items()}
                db.execute("BEGIN")
                return 200, store.list_items(db, root=root, **params)
    except (ValueError, UnicodeError):
        return _error("请检查筛选范围、搜索长度和页码")
    except sqlite3.Error:
        return _error("数据库暂不可用，请稍后刷新", 503)
    return _error("接口不存在", 404)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate keys")
    return result


def _notebook_object(pairs):
    # Keep every accepted payload compatible with the browser's backup loader.
    data = _unique(pairs)
    if data.keys() & {"__proto__", "prototype", "constructor"}:
        raise ValueError("reserved key")
    return data


def _body(request):
    notebook = request.path == "/api/notebooks"
    limit = {"/api/notebooks": notebooks.MAX_REQUEST, "/api/monitor": monitor.MAX_REQUEST}.get(request.path, 24576)
    lengths = request.headers.get_all("Content-Length") or []
    if (len(lengths) != 1 or not re.fullmatch(r"[1-9][0-9]{0,7}", lengths[0])
            or int(lengths[0]) > limit or request.headers.get_content_type() != "application/json"):
        raise ValueError("invalid body")
    raw = request.rfile.read(int(lengths[0]))
    if len(raw) != int(lengths[0]):
        raise ValueError("incomplete body")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_notebook_object if notebook else _unique)
    if not isinstance(data, dict):
        raise ValueError("object required")
    return data


def _start(server, root, action, *, domain=None):
    if action not in ("collect", "analyze"):
        return _error("不支持的操作")
    if action == "analyze" and not ai.configured(root):
        return _error("本机模型初筛未启用", 409)
    with START_LOCK:
        if action == "collect" and time.monotonic() < getattr(server, "next_run", 0):
            return _error("刚刚采集过，请间隔 30 秒再试", 429)
        job_id = pipeline.start(action, root, domain=domain)
        if action == "collect":
            server.next_run = time.monotonic() + 30
    return 202, {"id": job_id}


def post(request, root):
    if request.path == "/api/settings/queries":
        try:
            return 200, public_queries.handle(root, _body(request))
        except public_queries.Conflict:
            return _error("公开采集规则已变化，请重新读取后核对。", 409)
        except BlockingIOError:
            return _error("有任务正在运行，请稍后保存公开采集规则。", 409)
        except (public_queries.InvalidRule, collection.InvalidSettings) as exc:
            return _error(str(exc))
        except (ValueError, RecursionError):
            return _error("公开采集规则请求无效。")
        except OSError:
            return _error("无法读写公开采集规则，请检查本机文件权限。", 503)

    # Private records, including reads and undo snapshots, use the POST guard.
    if request.path == "/api/monitor":
        try:
            data = _body(request)
            with database.session(root) as db:
                db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN")
                return 200, monitor.read(db, datetime.now(TZ).date(), data, root=root)
        except (ValueError, RecursionError):
            return _error("请检查监测领域、日期范围和关键词格式。")
        except (OSError, sqlite3.Error):
            return _error("暂时无法查询本机监测记录，请重试。", 503)

    if request.path == "/api/notebooks":
        try:
            return 200, notebooks.handle(root, _body(request))
        except notebooks.Conflict:
            return _error("本机记录已在其他页面更新，请先备份当前编辑内容，再刷新页面。", 409)
        except notebooks.TooLarge:
            return _error("本机笔记总量超过 10 MiB，未保存。请先导出备份。", 413)
        except (ValueError, RecursionError):
            return _error("笔记格式或大小无效，未更改记录。")
        except (OSError, sqlite3.Error):
            return _error("本机笔记库暂不可用，请检查本机服务及数据库。", 503)

    # Even reading the configured endpoint requires the same-origin POST guard.
    if request.path in ("/api/settings/model", "/api/settings/collection"):
        try:
            data = _body(request)
            if request.path == "/api/settings/model":
                if data == {"action": "read"}:
                    return 200, model_settings.read(root)
                return model_settings.change(root, data)
            settings = collection.save(root, data)
            return 200, dict(settings, domains=COLLECTION_DOMAINS, **collection.options())
        except collection.InvalidSettings as exc:
            return _error(str(exc))
        except (ValueError, RecursionError):
            return _error("设置格式无效，请检查输入。")
        except BlockingIOError:
            return _error("已有任务正在运行，请结束后再保存。", 409)
        except OSError:
            return _error("无法读写设置，请检查本机文件权限。", 503)

    if request.path == "/api/repo-cases":
        try:
            return 200, _case_feed(root, repo_cases.change(root, _body(request)))
        except LookupError:
            return _error("仓库已不在当前样本中，请刷新后重试。", 404)
        except (ValueError, TypeError, RecursionError):
            return _error("无法更新开源案例，请核对仓库和操作。")
        except (OSError, sqlite3.Error):
            return _error("开源案例未能保存，请检查本地记录。", 503)
    if request.path == "/api/replies":
        try:
            return 200, watches.change(root, _body(request))
        except watches.Duplicate:
            return _error("已有跟踪记录覆盖这个主帖或评论。请在原讨论中继续跟进。", 409)
        except watches.Cooldown:
            return _error("刚刚检查过这条讨论，请间隔 1 分钟再试。", 429)
        except BlockingIOError:
            return _error("另一条讨论正在检查中，请稍后再试。", 409)
        except LookupError:
            return _error("未找到跟踪记录，请重新读取。", 404)
        except (ValueError, TypeError, AttributeError, OverflowError, RecursionError):
            return _error("请检查日期、跟踪状态及 Reddit 永久链接。发帖用主帖地址，追问用同帖评论地址。")
        except OSError:
            return _error("无法保存，请检查本机文件权限。", 503)
    match = REVIEW_PATH.fullmatch(request.path)
    domain_match = DOMAIN_PATH.fullmatch(request.path)
    if not match and not domain_match and request.path != "/api/run":
        return _error("接口不存在", 404)
    try:
        data = _body(request)
        # Older tabs may submit their first edit only. Omitting the version
        # must never authorize overwriting an existing decision.
        if (domain_match and set(data) - {"domain_version"} == {"domain", "revision"}
                and type(data["revision"]) is int and type(data.get("domain_version", 0)) is int
                and data["domain"] in ("", *DOMAINS)):
            with database.session(root) as db:
                return 200, store.set_domain(db, int(domain_match[1]), data["domain"], data["revision"],
                                             root=root, expected_version=data.get("domain_version", 0))
        if (match and set(data) - {"review_version"} == {"stage", "note", "revision"}
                and type(data["revision"]) is int and type(data.get("review_version", 0)) is int):
            with database.session(root) as db:
                return 200, store.review(db, int(match[1]), "user", data["stage"],
                                         data["note"], revision=data["revision"], root=root,
                                         expected_version=data.get("review_version", 0))
        if request.path == "/api/run":
            if set(data) == {"action"}:
                return _start(request.server, root, data["action"])
            if set(data) == {"action", "domain"} and data["action"] == "collect":
                if data["domain"] not in COLLECTION_DOMAINS:
                    return _error("请选择可采集的领域或全部领域")
                return _start(request.server, root, "collect", domain=data["domain"])
    except collection.InvalidSettings as exc:
        return _error(str(exc), 409)
    except store.RevisionConflict:
        return _error("原文或领域已更新，请核对后重新选择。" if domain_match else
                      "原文或审阅已更新，草稿仍保留。请核对最新记录后再保存。", 409)
    except (ValueError, RecursionError):
        return _error("请检查请求格式、审阅状态和笔记长度")
    except LookupError:
        return _error("未找到这条观察", 404)
    except BlockingIOError:
        return _error("已有任务正在运行", 409)
    except (sqlite3.Error, OSError, RuntimeError):
        return _error("暂时无法操作，请检查本机任务记录", 503)
    return _error("请求字段无效")
