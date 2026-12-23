"""Strict, same-origin loopback API. No arbitrary commands or caller-supplied paths."""
import json
import re
import sqlite3
import threading
import time
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

from .. import ai, database, handoff, pipeline, repo_cases, store, watches
from ..common import UTC
from ..reports import snapshot

REVIEW_PATH = re.compile(r"/api/observations/([1-9][0-9]{0,18})/review")
START_LOCK = threading.Lock()


def _error(message, code=400):
    return code, {"error": message}


def get(root, path):
    url = urlsplit(path)
    if url.path in ("/api/outreach", "/api/repo-cases") and path != url.path:
        return _error("接口不存在", 404)
    if path == "/api/outreach":
        try:
            return 200, handoff.feed(root)
        except (ValueError, OSError, LookupError, RecursionError, TypeError, OverflowError, AttributeError):
            return _error("无法核对已回复的讨论，请检查本机待回复清单。", 503)
    if path == "/api/repo-cases":
        try:
            return 200, repo_cases.feed(root)
        except (ValueError, OSError, LookupError, RecursionError, TypeError):
            return _error("无法读取本机开源案例，请检查记录文件", 503)
    if path in ("/api/replies", "/api/replies/summary"):
        try:
            return 200, watches.inbox(root, summary=path.endswith("/summary"))
        except OSError:
            return _error("无法读取本机回复记录，请检查目录权限", 503)
    try:
        with database.session(root) as db:
            if path == "/api/status":
                return 200, pipeline.status(db, root)
            if path == "/api/runs":
                return 200, {"items": pipeline.runs(db)}
            if path == "/api/workspace":
                try:
                    db.execute("BEGIN")
                    return 200, snapshot.workspace(db, datetime.now(UTC), root)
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


def _start(server, root, action):
    if action not in ("collect", "analyze"):
        return _error("不支持的操作")
    if action == "analyze" and not ai.configured(root):
        return _error("本机模型初筛未启用", 409)
    with START_LOCK:
        if action == "collect" and time.monotonic() < getattr(server, "next_run", 0):
            return _error("刚刚采集过，请间隔 30 秒再试", 429)
        job_id = pipeline.start(action, root)
        if action == "collect":
            server.next_run = time.monotonic() + 30
    return 202, {"id": job_id}


def post(request, root):
    if request.path == "/api/repo-cases":
        try:
            return 200, repo_cases.change(root, _body(request))
        except LookupError:
            return _error("仓库已不在当前样本中，请刷新后重试。", 404)
        except (ValueError, TypeError, RecursionError):
            return _error("无法更新开源案例，请核对仓库和操作。")
        except OSError:
            return _error("开源案例未能保存，请检查本地记录。", 503)
    if request.path == "/api/replies":
        try:
            return 200, watches.change(root, _body(request))
        except watches.Duplicate:
            return _error("这条评论已在跟踪列表中。", 409)
        except watches.Cooldown:
            return _error("刚刚检查过这条讨论，请间隔 1 分钟再试。", 429)
        except BlockingIOError:
            return _error("另一条讨论正在检查中，请稍后再试。", 409)
        except LookupError:
            return _error("未找到跟踪记录，请重新读取。", 404)
        except (ValueError, TypeError, AttributeError, OverflowError, RecursionError):
            return _error("请检查日期、跟踪状态和 Reddit 评论永久链接。续贴须来自同一原帖。")
        except OSError:
            return _error("无法保存，请检查本机文件权限。", 503)
    match = REVIEW_PATH.fullmatch(request.path)
    if not match and request.path != "/api/run":
        return _error("接口不存在", 404)
    try:
        data = _body(request)
        if match and set(data) == {"stage", "note", "revision"} and type(data["revision"]) is int:
            with database.session(root) as db:
                return 200, store.review(db, int(match[1]), "user", data["stage"],
                                         data["note"], revision=data["revision"], root=root)
        if request.path == "/api/run" and set(data) == {"action"}:
            return _start(request.server, root, data["action"])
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
