"""Local-only model settings. A probe can activate only the profile it tested."""
from dataclasses import dataclass, field
import secrets
import threading
import time
from typing import Optional

from .. import ai, config
from ..common import run_lock

_TTL = 300
_LOCK = threading.Lock()
_PENDING = {}
_TARGET = {"action", "provider", "base_url", "model"}
_PROBLEMS = {
    "authentication_failed": "认证失败，请核对 API Key 和模型权限。",
    "insufficient_balance": "渠道余额不足。",
    "timeout": "连接超时，请检查地址和网络。",
    "network_error": "连接失败，请检查地址、网络与 HTTPS 证书。",
    "request_rejected": "请求被拒绝，请核对基础地址和模型 ID。",
    "rate_limited": "渠道限流，请稍后重试。",
    "retry_later": "渠道暂时繁忙，请稍后重试。",
    "service_unavailable": "渠道暂时不可用，请稍后重试。",
}


@dataclass
class _Pending:
    ticket: str = field(repr=False)
    expires: float
    version: Optional[tuple]
    profile: dict = field(repr=False)
    timer: threading.Timer


def read(root):
    provider = config.load_provider(root)
    return dict(provider.public(), base_url=provider.base_url, official_url=config.OFFICIAL,
                official_model=config.DEFAULT_MODEL)


def _version(root):
    """An intervening CLI save must invalidate even an unexpired test."""
    try:
        stat = (root / config.PROFILE).lstat()
    except FileNotFoundError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_ctime_ns


def _discard(root):
    pending = _PENDING.pop(root, None)
    if pending:
        pending.timer.cancel()


def _expire(root, ticket):
    with _LOCK:
        if root in _PENDING and _PENDING[root].ticket == ticket:
            del _PENDING[root]


def _probe(root, profile):
    target = config.parse_profile(profile)
    version = _version(root)
    _discard(root)
    config.probe(target)
    ticket = secrets.token_urlsafe(32)
    # The timer retains only the ticket, so replacing a draft releases the key promptly.
    timer = threading.Timer(_TTL, _expire, (root, ticket))
    timer.daemon = True
    timer.start()
    _PENDING[root] = _Pending(ticket, time.monotonic() + _TTL, version, profile, timer)
    return 200, {"ticket": ticket}


def _change(root, body):
    action = body.get("action")
    if action == "test" and set(body) == _TARGET | {"key"}:
        return _probe(root, dict(provider=body["provider"], model=body["model"],
                                 base_url=body["base_url"], protocol=config.PROTOCOL,
                                 enabled=True, key=body["key"]))

    with run_lock(root):
        if action == "enable" and set(body) == {"action", "ticket"}:
            pending = _PENDING.get(root)
            if (not pending or pending.ticket != body["ticket"]
                    or time.monotonic() >= pending.expires or pending.version != _version(root)):
                return 409, {"error": "测试已失效，请重新测试连接。"}
            profile = pending.profile
        elif action == "draft" and set(body) == _TARGET:
            profile = dict(provider=body["provider"], model=body["model"],
                           base_url=body["base_url"], protocol=config.PROTOCOL, enabled=False)
        elif action == "disable" and set(body) == {"action"}:
            current = config.load_provider(root)
            if current.provider == "invalid":
                return 409, {"error": "当前配置不可用，请重新配置渠道。"}
            profile = dict(provider=current.provider, model=current.model, base_url=current.base_url,
                           protocol=config.PROTOCOL, enabled=False)
        else:
            return 400, {"error": "请核对模型设置操作和字段。"}
        config.write_profile(root, profile)
        _discard(root)
        return 200, read(root)


def change(root, body):
    # Single local settings editor. Keep the pipeline lock free during network I/O.
    if not _LOCK.acquire(False):
        return 409, {"error": "正在处理另一项模型设置，请稍后重试。"}
    try:
        return _change(root, body)
    except ai.AnalysisError as exc:
        reason = _PROBLEMS.get(exc.code, "返回格式不符合初筛要求，请核对渠道协议和模型。")
        return 502, {"error": "测试失败，原配置未变。" + reason}
    except (ValueError, TypeError):
        return 400, {"error": "请核对渠道、基础地址、模型 ID 和 API Key。连接测试需要 HTTPS。"}
    except BlockingIOError:
        return 409, {"error": "任务正在运行，请结束后再修改模型设置。"}
    except (OSError, RuntimeError):
        return 503, {"error": "无法处理模型设置，请检查本机服务和文件权限。"}
    finally:
        _LOCK.release()
