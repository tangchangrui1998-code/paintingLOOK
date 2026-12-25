"""Strict, same-origin loopback API. No arbitrary commands or caller-supplied paths."""
import json
import re
import sqlite3
import threading
import time
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

from .. import ai, cn_outreach, cn_tracking, cn_trials, collection, database, dsh, handoff, pipeline, repo_cases, store, watches, xianyu
from ..collectors.domain_queries import COLLECTION_DOMAINS
from ..common import UTC
from ..reports import domains, snapshot
from ..store.categories import DOMAINS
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
    if url.path in ("/api/outreach", "/api/repo-cases", "/api/cn-outreach", "/api/cn-tracking", "/api/xianyu") and path != url.path:
        return _error("接口不存在", 404)
    if path in ("/api/cn-trials", "/api/dsh"):
        try:
            module = cn_trials if path == "/api/cn-trials" else dsh
            return 200, module.feed(root)
        except (ValueError, OSError, sqlite3.Error, TypeError):
            return _error("国内实验或任务单读取失败，请检查本机数据库。", 503)
    if path == "/api/cn-outreach":
        try:
            return 200, cn_outreach.feed(root)
        except (ValueError, OSError, sqlite3.Error, RecursionError, TypeError):
            return _error("无法读取国内获客记录，请检查本机清单和数据库", 503)
    if path == "/api/cn-tracking":
        try:
            return 200, cn_tracking.inbox(root)
        except (ValueError, OSError, sqlite3.Error, RecursionError, TypeError):
            return _error("无法读取国内跟踪记录，请检查本机数据库", 503)
    if path == "/api/xianyu":
        try:
            return 200, xianyu.feed(root)
        except (ValueError, OSError, sqlite3.Error, RecursionError, TypeError):
            return _error("无法读取闲鱼验证记录，请检查本机数据库", 503)
    if path == "/api/settings/collection":
        try:
            settings = collection.load(root)
        except collection.InvalidSettings:
            settings = dict(collection.defaults(), invalid=True)
        except OSError:
            return _error("无法读取采集设置，请检查文件权限。", 503)
        return 200, dict(settings, available=collection.defaults()["sources"], domains=COLLECTION_DOMAINS)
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
                return 200, dict(pipeline.status(db, root), domain_counts=store.domain_counts(db, root=root),
                                 cn_unread=cn_tracking.unread_count(db))
            if path == "/api/runs":
                return 200, {"items": pipeline.runs(db)}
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


def _body(request):
    lengths = request.headers.get_all("Content-Length") or []
    if (len(lengths) != 1 or not re.fullmatch(r"[1-9]\d{0,4}", lengths[0])
            or int(lengths[0]) > 24576 or request.headers.get_content_type() != "application/json"):
        raise ValueError("invalid body")
    raw = request.rfile.read(int(lengths[0]))
    if len(raw) != int(lengths[0]):
        raise ValueError("incomplete body")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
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
    # Even reading the configured endpoint requires the same-origin POST guard.
    if request.path in ("/api/settings/model", "/api/settings/collection"):
        try:
            data = _body(request)
            if request.path == "/api/settings/model":
                if data == {"action": "read"}:
                    return 200, model_settings.read(root)
                return model_settings.change(root, data)
            settings = collection.save(root, data)
            return 200, dict(settings, available=collection.defaults()["sources"], domains=COLLECTION_DOMAINS)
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
    if request.path in ("/api/cn-trials", "/api/dsh"):
        try:
            module = cn_trials if request.path == "/api/cn-trials" else dsh
            return 200, module.change(root, _body(request))
        except (cn_trials.Conflict, dsh.Conflict) as exc:
            return _error(str(exc), 409)
        except (cn_trials.Invalid, dsh.Invalid) as exc:
            return _error(str(exc))
        except (ValueError, TypeError, AttributeError, RecursionError, OverflowError):
            return _error("请核对国内实验或任务单字段。")
        except (OSError, sqlite3.Error):
            return _error("无法保存，请检查本机数据库。", 503)
    if request.path == "/api/cn-outreach":
        try:
            return 200, cn_outreach.change(root, _body(request))
        except sqlite3.IntegrityError:
            return _error("请先从进行中的国内实验解除关联。", 409)
        except cn_outreach.Invalid as exc:
            return _error(str(exc))
        except LookupError:
            return _error("未找到这条记录", 404)
        except (ValueError, TypeError, AttributeError, RecursionError):
            return _error("请检查平台、类型、链接、日期和内容。")
        except (OSError, sqlite3.Error):
            return _error("无法保存，请检查本机记录", 503)
    if request.path == "/api/cn-tracking":
        try:
            return 200, cn_tracking.change(root, _body(request))
        except LookupError:
            return _error("未找到这条回复", 404)
        except (ValueError, TypeError, AttributeError, RecursionError):
            return _error("请检查请求格式和回复编号。")
        except (OSError, sqlite3.Error):
            return _error("无法保存，请检查本机记录", 503)
    if request.path == "/api/xianyu":
        try:
            return 200, xianyu.change(root, _body(request))
        except xianyu.Conflict as exc:
            return _error(str(exc), 409)
        except LookupError:
            return _error("未找到这个宝贝", 404)
        except (ValueError, TypeError, AttributeError, RecursionError):
            return _error("请检查链接、价格、日期和回填数字。")
        except (OSError, sqlite3.Error):
            return _error("无法保存，请检查本机记录", 503)
    match = REVIEW_PATH.fullmatch(request.path)
    domain_match = DOMAIN_PATH.fullmatch(request.path)
    if not match and not domain_match and request.path != "/api/run":
        return _error("接口不存在", 404)
    try:
        data = _body(request)
        if (domain_match and set(data) == {"domain", "revision"} and type(data["revision"]) is int
                and data["domain"] in ("", *DOMAINS)):
            with database.session(root) as db:
                return 200, store.set_domain(db, int(domain_match[1]), data["domain"], data["revision"], root=root)
        if match and set(data) == {"stage", "note", "revision"} and type(data["revision"]) is int:
            with database.session(root) as db:
                return 200, store.review(db, int(match[1]), "user", data["stage"],
                                         data["note"], revision=data["revision"], root=root)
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
        return _error("原文已更新，请核对新版后再保存", 409)
    except (ValueError, RecursionError):
        return _error("请检查请求格式、审阅状态和笔记长度")
    except LookupError:
        return _error("未找到这条观察", 404)
    except BlockingIOError:
        return _error("已有任务正在运行", 409)
    except (sqlite3.Error, OSError, RuntimeError):
        return _error("暂时无法操作，请检查本机任务记录", 503)
    return _error("请求字段无效")
