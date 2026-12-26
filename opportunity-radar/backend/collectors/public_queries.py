"""Opt-in public search inputs. Only validated editor data may reach the feeds."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
import re
from uuid import uuid4

from .domain_queries import SAMPLES, issue_query
from .. import collection
from ..ai.policy import _PRIVATE
from ..common import UTC, run_lock, write

PATH = "data/public-queries.json"
_DEFAULTS = {sample.domain: sample for sample in SAMPLES}
_REPO = re.compile(r"(?![^/]*--)[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/(?!\.{1,2}$)[A-Za-z0-9_.-]{1,100}")
_WORD = re.compile(r"[A-Za-z0-9\u3400-\u9fff][A-Za-z0-9\u3400-\u9fff_.+-]*")


class Conflict(Exception):
    pass


class InvalidRule(ValueError):
    """Only fixed user-facing messages; never echo a search term in an error."""


def _rule(sample):
    return dict(domain=sample.domain, repos=list(sample.repos), issue=sample.issue,
                comments=list(sample.comments))


def _term(text):
    return (isinstance(text, str) and 1 <= len(text) <= 48 and not _PRIVATE.search(text)
            and all(_WORD.fullmatch(w) and w.lower() not in ("and", "or", "not") for w in text.split(" ")))


def _sample(rule):
    if not isinstance(rule, dict) or set(rule) != {"domain", "repos", "issue", "comments"}:
        raise InvalidRule("请检查公开采集规则字段。")
    domain = rule["domain"]
    if not isinstance(domain, str) or domain not in _DEFAULTS:
        raise InvalidRule("请选择一个可采集的领域。")
    base = _DEFAULTS[domain]
    repos, comments = rule["repos"], rule["comments"]
    if (not isinstance(repos, list) or not 1 <= len(repos) <= 4
            or not all(isinstance(s, str) and _REPO.fullmatch(s) and not _PRIVATE.search(s) for s in repos)
            or len({s.lower() for s in repos}) != len(repos)):
        raise InvalidRule("请填 1 至 4 个不同的公开仓库，格式为 owner/repo，请勿填写链接或密钥。")
    if (not _term(rule["issue"]) or not isinstance(comments, list) or not 1 <= len(comments) <= len(base.comments)
            or not all(_term(s) for s in comments) or len({s.lower() for s in comments}) != len(comments)):
        raise InvalidRule("请核对检索词数量与格式。每项最多 48 字，不支持查询语法、重复词或敏感内容。")
    sample = base._replace(repos=tuple(repos), issue=rule["issue"], comments=tuple(comments))
    if len(issue_query("2000-01-01", sample.repos, sample.issue)) > 256:
        raise InvalidRule("GitHub 查询过长，请缩短议题词或减少仓库。")
    return sample


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _read(root):
    path = root / PATH
    if path.is_symlink():
        raise OSError("invalid settings path")
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return "initial", SAMPLES
    version = sha256(raw).hexdigest()
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        # Every domain must be explicitly accounted for. Truncation must not
        # silently restore a broader default query.
        if (not isinstance(obj, dict) or set(obj) != {"revision", "rules"}
                or not isinstance(obj["revision"], str) or not re.fullmatch("[0-9a-f]{32}", obj["revision"])
                or not isinstance(obj["rules"], list) or len(obj["rules"]) != len(SAMPLES)):
            raise ValueError("invalid settings")
        samples = tuple(_sample(rule) for rule in obj["rules"])
        if [sample.domain for sample in samples] != list(_DEFAULTS):
            raise ValueError("missing domain")
        return version, samples
    except (ValueError, RecursionError):
        return version, None


def for_run(root):
    """Called under the job lock before an external request can be scheduled."""
    try:
        _, samples = _read(root)
    except OSError as exc:
        raise collection.InvalidSettings("公开采集规则无法读取，请检查本机文件权限。") from exc
    if samples is None:
        raise collection.InvalidSettings("公开采集规则已损坏，请先在采集设置中恢复默认规则。")
    return samples


def _response(version, samples):
    defaults = [_rule(s) for s in SAMPLES]
    return dict(version=version, defaults=defaults, invalid=samples is None,
                rules=[_rule(s) for s in samples] if samples is not None else defaults)


def handle(root, data):
    action = data.get("action")
    if data == {"action": "read"}:
        return _response(*_read(root))
    if action in ("preview", "save") and set(data) == {"action", "version", "rule"}:
        candidate = _sample(data["rule"])
    elif (action == "reset" and set(data) == {"action", "version", "domain"}
          and isinstance(data["domain"], str) and data["domain"] in _DEFAULTS):
        candidate = _DEFAULTS[data["domain"]]
    elif action == "repair" and set(data) == {"action", "version"}:
        candidate = None
    else:
        raise InvalidRule("请检查公开采集规则操作。")
    if not isinstance(data["version"], str):
        raise InvalidRule("缺少配置版本，请重新读取。")

    def current():
        version, samples = _read(root)
        if version != data["version"] or (samples is None) != (action == "repair"):
            raise Conflict
        return samples

    if action == "preview":
        state = _response(data["version"], current())
        since = datetime.now(UTC) - timedelta(days=collection.load(root)["days"])
        state["preview"] = dict(github=issue_query(since.date(), candidate.repos, candidate.issue),
                                hn=list(candidate.comments), limit=candidate.limit)
        return state

    with run_lock(root):
        samples = current()
        updated = SAMPLES if candidate is None else tuple(
            candidate if s.domain == candidate.domain else s for s in samples)
        # A new nonce also detects edits followed by a reset to the same values.
        payload = dict(revision=uuid4().hex, rules=[_rule(s) for s in updated])
        body = json.dumps(payload, ensure_ascii=False) + "\n"
        write(root / PATH, body)
        return _response(sha256(body.encode()).hexdigest(), updated)
