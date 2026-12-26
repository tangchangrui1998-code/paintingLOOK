"""Defaults shared by the local workbench, scheduled jobs and CLI."""
import json

from .collectors import feeds, forums
from .collectors.domain_queries import COLLECTION_DOMAINS
from .common import run_lock, write

PATH = "data/focus.json"


class InvalidSettings(ValueError):
    """A broken preference must not trigger a broader or more expensive job."""


def defaults():
    return dict(domain="all", days=7, limit=50, sources=feeds.enabled("all"))


def options():
    available = list(feeds.SOURCES)
    items = [dict(source=name, domain=forum.domain, url=forum.url)
             for name, forum in forums.FORUMS.items() if name in available]
    return dict(available=available, **({"forums": items} if items else {}))


def validate(data):
    if not isinstance(data, dict) or set(data) != {"domain", "days", "limit", "sources"}:
        raise ValueError("invalid collection settings")
    days, limit, sources = data["days"], data["limit"], data["sources"]
    if (data["domain"] not in COLLECTION_DOMAINS
            or type(days) is not int or not 1 <= days <= 14
            or type(limit) is not int or not 1 <= limit <= 2000
            or not isinstance(sources, list) or not sources
            or not all(isinstance(s, str) and s in feeds.SOURCES for s in sources)
            or len(set(sources)) != len(sources)):
        raise ValueError("invalid collection range")
    if not feeds.enabled(data["domain"], sources):
        raise InvalidSettings("当前领域没有适用的已启用来源，请在采集设置中调整来源或领域。")
    return dict(domain=data["domain"], days=days, limit=limit, sources=[s for s in feeds.SOURCES if s in sources])


def load(root):
    path = root / PATH
    try:
        if path.is_symlink():
            raise ValueError("invalid collection path")
        data = json.loads(path.read_text(encoding="utf-8"))
        # Older installs store just the focus. Never expand a partially written range.
        if isinstance(data, dict) and set(data) == {"domain"}:
            data = dict(defaults(), domain=data["domain"])
        return validate(data)
    except FileNotFoundError:
        return defaults()
    except (ValueError, RecursionError) as exc:
        raise InvalidSettings("采集配置无效，请在「采集与模型设置」中重新保存采集范围。") from exc


def save(root, data):
    settings = validate(data)
    with run_lock(root):
        write(root / PATH, json.dumps(settings, ensure_ascii=False) + "\n")
    return settings
