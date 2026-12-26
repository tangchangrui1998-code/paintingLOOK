"""Fixed public query budget. These rules never take terms from private notes."""
import json
import re
from typing import NamedTuple


class Sample(NamedTuple):
    domain: str
    repos: tuple
    issue: str
    comments: tuple
    limit: int = 25


# Keep the original video coverage first. One issue search per row leaves room
# for both discovery searches. New topics use small samples, without pagination.
SAMPLES = (
    Sample("视频与剪辑", ("Comfy-Org/ComfyUI", "Comfy-Org/ComfyUI_frontend",
                    "Kosinkadink/ComfyUI-VideoHelperSuite", "Wan-Video/Wan2.2"),
           "video", ("AI video", "ComfyUI", "video generation"), 100),
    Sample("音频与语音", ("audacity/audacity", "openai/whisper"), "audio", ("transcription",)),
    Sample("图像与设计", ("penpot/penpot", "photopea/photopea", "excalidraw/excalidraw"),
           "image", ("figma",)),
    Sample("AI 与自动化", ("n8n-io/n8n", "langflow-ai/langflow"), "workflow", ("automation",)),
    Sample("文档与数据", ("Stirling-Tools/Stirling-PDF", "mozilla/pdf.js"), "pdf", ("spreadsheet",)),
    Sample("开发与运维", ("docker/compose", "portainer/portainer"), "docker", ("deployment",)),
    Sample("运营与商业", ("woocommerce/woocommerce", "medusajs/medusa"), "checkout", ("billing",)),
)
COLLECTION_DOMAINS = ("all", *(sample.domain for sample in SAMPLES))
_REPOS = {repo.lower(): sample.domain for sample in SAMPLES for repo in sample.repos}


def selected(domain, samples=SAMPLES):
    if domain == "all":
        return samples
    for sample in samples:
        if sample.domain == domain:
            return (sample,)
    raise ValueError("invalid focus domain")


def issue_query(day, repos, term):
    """Keep the local preview and the single live GitHub query identical."""
    scope = " ".join("repo:" + repo for repo in repos)
    return f"is:issue {scope} created:>={day} {term} in:title,body"


def focus(root):
    """Local sampling preference. A broken preference must not widen a run."""
    try:
        raw = (root / "data/focus.json").read_text(encoding="utf-8")
    except FileNotFoundError:
        return "all"
    value = json.loads(raw)
    domain = value.get("domain") if isinstance(value, dict) else None
    selected(domain)
    return domain


def issue_domain(url):
    """Only these curated public issue URLs have an unambiguous source domain."""
    match = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/[0-9]+/?", url, re.I)
    return _REPOS.get(match[1].lower(), "") if match else ""
