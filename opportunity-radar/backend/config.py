"""Local model configuration. An explicit profile always overrides legacy keys."""
from dataclasses import dataclass, field
import getpass
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .common import ROOT, run_lock

DEFAULT_MODEL = "deepseek-flash"
OFFICIAL = "https://api.deepseek.com"
PROFILE = "data/ai-provider.json"
PROTOCOL = "openai-completions"


@dataclass(frozen=True)
class Provider:
    provider: str
    model: str
    base_url: str = field(repr=False)
    key: str = field(default="", repr=False)

    @property
    def configured(self):
        return bool(self.key) and self.provider in ("official", "custom") and self.base_url.startswith("https://")

    def public(self):
        return dict(provider=self.provider, model=self.model, configured=self.configured,
                    draft=self.provider == "custom" and not self.configured,
                    requires_https=self.base_url.startswith("http://"))


def _private_text(path, limit):
    """Check the open descriptor so a symlink swap cannot bypass the permission test."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_size > limit):
            raise ValueError("invalid private file")
        raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("oversize private file")
        return raw.decode("ascii").strip()


def deepseek_key(root=ROOT):
    """Compatibility only. This value may be used at the official endpoint only."""
    value = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if value:
        return value
    try:
        value = _private_text(root / "data/deepseek.key", 512)
    except (ValueError, OSError):
        return ""
    return value if value and value.isprintable() and not any(c.isspace() for c in value) else ""


def _validate_target(base_url, model):
    if not isinstance(base_url, str) or not re.fullmatch(
            r"https?://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9._~-]+)*/?", base_url):
        raise ValueError("invalid base URL")
    parts = urlsplit(base_url)
    if (not parts.hostname or parts.port == 0 or len(base_url) > 512
            or any(s in (".", "..") for s in parts.path.split("/"))
            or parts.path.rstrip("/").endswith(("/chat/completions", "/responses", "/messages"))):
        raise ValueError("expected base URL")
    if (not isinstance(model, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,99}", model)
            or re.search(r"(?:^|/)(?:sk-|gh[pousr]_|github_pat_|Bearer)", model, re.I)):
        raise ValueError("invalid model")


def parse_profile(data):
    if not isinstance(data, dict) or data.get("protocol") != PROTOCOL:
        raise ValueError("unsupported protocol")
    fields = {"provider", "model", "base_url", "enabled", "protocol"}
    if data.get("enabled") is True:
        fields.add("key")
    if set(data) != fields or type(data["enabled"]) is not bool:
        raise ValueError("invalid profile")
    name, url, model = data["provider"], data["base_url"], data["model"]
    _validate_target(url, model)
    url = url.rstrip("/")
    if name == "official":
        if (url, model) != (OFFICIAL, DEFAULT_MODEL):
            raise ValueError("invalid official endpoint")
    elif name != "custom":
        raise ValueError("unknown provider")
    key = data.get("key", "")
    if data["enabled"] and (not url.startswith("https://") or not isinstance(key, str)
                            or not re.fullmatch(r"[!-~]{12,510}", key) or key in model or key in url):
        raise ValueError("invalid credential or endpoint")
    return Provider(name, model, url, key)


def load_provider(root=ROOT):
    try:
        raw = _private_text(root / PROFILE, 4096)
    except FileNotFoundError:
        return Provider("official", DEFAULT_MODEL, OFFICIAL, deepseek_key(root))
    except (OSError, ValueError):
        return Provider("invalid", "", "")
    try:
        return parse_profile(json.loads(raw))
    except (ValueError, RecursionError):
        return Provider("invalid", "", "")


def write_profile(root, profile):
    """Atomically replace a validated local profile while the caller holds run_lock."""
    parse_profile(profile)
    path = root / PROFILE
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(json.dumps(profile).encode("ascii"))
            tmp.flush()
            os.fsync(tmp.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def _save(root, profile):
    with run_lock(root):
        write_profile(root, profile)


def probe(target):
    """Exercise the same output checks as a batch without using any real records."""
    from . import ai
    ai.analyze(dict(source="GitHub", kind="GitHub 议题", title="Example: duplicate files",
                    excerpt="My fictional batch job exported the same clip twice."),
               provider=target, attempts=1)


def configure(root=ROOT):
    """Separate consent for a synthetic probe and for sending actual observations."""
    from . import ai
    if not sys.stdin.isatty():
        print("请在本机交互终端中运行。")
        return 1
    choice = input("选择渠道，1 自定义 OpenAI Chat Completions，2 DeepSeek 官方，回车取消 > ").strip()
    if choice not in ("1", "2"):
        return 0
    custom = choice == "1"
    url, model = OFFICIAL, DEFAULT_MODEL
    if custom:
        current = load_provider(root)
        previous = current.model if current.provider == "custom" else ""
        url = input("输入供应商 Base URL，需保留版本路径，勿含密钥 > ").strip()
        model = input(f"模型 ID [{previous}] > ").strip() or previous
    profile = dict(provider="custom" if custom else "official", protocol=PROTOCOL,
                   base_url=url, model=model, enabled=False)
    try:
        target = parse_profile(profile)
    except ValueError:
        print("地址或模型名无效。请输入基础路径，去掉查询参数和 /chat/completions。")
        return 1
    if target.public()["requires_https"]:
        print("HTTP 仅可保存未启用草稿。不会读取新密钥或发送请求。")
        if input("替换当前设置并暂停初筛？输入 yes 确认 > ").strip() == "yes":
            _save(root, profile)
            print("已保存未启用草稿。")
        return 0
    print(f"将使用 {model}，目标为 {target.base_url}/chat/completions")
    if input("确认仅向这里发送一次虚构样本做测试？可能计费。输入 yes 继续 > ").strip() != "yes":
        return 0
    key = getpass.getpass("输入该渠道的 API Key（隐藏输入） > ").strip()
    profile.update(enabled=True, key=key)
    try:
        target = parse_profile(profile)
    except ValueError:
        print("配置格式无效，未发送或保存。")
        return 1
    try:
        probe(target)
    except ai.AnalysisError as exc:
        print(f"样本测试失败（{exc.code}），原设置未改动。请核对协议、地址和模型。")
        return 1
    print("样本通过。启用后，手动和定时采集会向此渠道发送通过检查的公开标题和摘要。")
    if input("替换本机配置并启用？输入 yes 确认 > ").strip() == "yes":
        _save(root, profile)
        print("已保存到 Git 忽略的本机配置文件，刷新工作台即可。")
    else:
        print("原设置未改动。")
    return 0
