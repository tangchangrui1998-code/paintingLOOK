"""Local classification rules and review hints. Never call a model."""
import json
import re

from ..collectors.domain_queries import issue_domain
from ..collectors.forums import topic_domain

# The first matching topic wins. Prefer curated descriptions, then titles, then excerpts.
# The translated cue is deliberately narrower than the domain label.
TOPICS = {
    "视频与剪辑": (
        ("视频", "video videos footage clips ffmpeg filmmaking film films storyboard storyboards dubbing "
                "i2v t2v videogen ltxvideo videohelpersuite "
                "reels shorts kling seedance 视频 剪辑 成片 镜头 影片"),
        ("字幕", "subtitles subtitle caption captions srt vtt 字幕"),
        ("动画", "animation animations animator 动画 动效"),
    ),
    "音频与语音": (
        ("音频", "audio music sound podcast podcasts audacity 音频 音乐 播客"),
        ("语音", "voice speech tts transcription whisper 转写 语音 配音"),
    ),
    "图像与设计": (
        ("图像", "image images photo photos svg illustration photoshop 图像 图片 绘图 插画"),
        ("设计", "figma design templates excalidraw penpot 原型 平面设计 排版"),
    ),
    "AI 与自动化": (
        ("智能体", "agent agents agentic mcp 智能体"),
        ("生成式 AI", "llm llms gpt chatgpt claude comfyui diffusion prompts ai 大模型 提示词 人工智能"),
        ("工作流", "automation automate workflow workflows n8n 自动化 工作流"),
    ),
    "文档与数据": (
        ("文档处理", "pdf markdown document documents notion ocr 文档 笔记"),
        ("表格", "csv excel spreadsheet spreadsheets workbook 表格"),
        ("数据分析", "analytics dashboards dashboard 数据分析 报表"),
    ),
    "开发与运维": (
        ("编程", "code coding compiler javascript typescript python rust sdk api 编程 代码 开发工具"),
        ("部署", "docker kubernetes deployment deploy serverless devops 部署 运维"),
        ("数据库", "database sqlite sql mysql postgres 数据库"),
    ),
    "运营与商业": (
        ("营销", "marketing seo newsletter newsletters advertising 营销 推广 获客"),
        ("支付", "billing payment payments invoice invoices checkout ecommerce woocommerce 支付 发票 账单 电商"),
        ("收入", "revenue mrr arr monetization 收入 营收 变现"),
    ),
}
DOMAINS = (*TOPICS, "未分类")
_ZH = re.compile(r"[\u4e00-\u9fff]")
_WORDS = re.compile(r"[a-z][a-z0-9]*")
_RULES = [(domain, cue, {term for term in terms.split() if term.isascii()},
           tuple(term for term in terms.split() if not term.isascii()))
          for domain, topics in TOPICS.items() for cue, terms in topics]
_ACTIONS = {
    "批量处理": {"batch", "batches", "bulk"},
    "导入": {"import", "importing"},
    "导出": {"export", "exporting"},
    "重命名": {"rename", "renaming"},
    "文件名": {"filenames", "filename"},
    "同步": {"sync", "synchronization"},
    "价格": {"pricing", "price"},
    "性能": {"performance", "slow", "latency"},
    "崩溃": {"crash", "crashes", "crashed"},
    "安装": {"installation", "install"},
}


def descriptions(root):
    """Repository IDs remain stable when names change or are reused."""
    if root is None:
        return {}
    path = root / "intel/repo-zh.json"
    try:
        if path.is_symlink():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {"repo:" + key: row["summary"].strip() for key, row in data.items()
            if key.isdecimal() and isinstance(row, dict) and isinstance(row.get("summary"), str)
            and _ZH.search(row["summary"]) and row["summary"].strip() != "未知"
            and not re.search(r"[\ud800-\udfff]", row["summary"])}


def classify(description, title, excerpt):
    for text in (description, title, excerpt):
        if not text:
            continue
        words = set(_WORDS.findall(text.lower()))
        chinese = _ZH.search(text)
        generic = None
        for domain, cue, terms, zh in _RULES:
            if not words.isdisjoint(terms) or (chinese and any(term in text for term in zh)):
                # Prefer the actual task in “AI invoice” or “AI PDF” over the technology.
                if cue == "生成式 AI":
                    generic = domain, cue
                    continue
                return domain, cue
        if generic:
            return generic
    return "未分类", ""


def automatic(description, title, excerpt, url):
    # For HN the headline belongs to the story, not to the comment we collected.
    if url.startswith("https://news.ycombinator.com/item?"):
        topic, cue = classify(description, excerpt, title)
        if (cue == "生成式 AI" and "comfyui" in excerpt.lower()
                and classify("", title, "")[0] == "视频与剪辑"):
            return "视频与剪辑"
        return topic
    return issue_domain(url) or topic_domain(url) or classify(description, title, excerpt)[0]


def _intro(item, description, cue):
    if description:
        return "仓库简介", description
    summary = (item["analysis"] or {}).get("summary", "")
    if _ZH.search(summary) and summary != "未知":
        return "模型初筛", summary
    # Strip known field labels from human-compiled ledger entries before language detection.
    labels = {"需求证据": "事实摘要", "竞品记录": "功能", "收入案例": "案例"}
    lines = item["excerpt"].splitlines()
    if item["kind"] in labels:
        prefix = labels[item["kind"]] + " · "
        lines = [s[len(prefix):] for s in lines if s.startswith(prefix)]
    for line in [*lines, item["title"]]:
        if _ZH.search(line) and "内容已隐藏" not in line:
            return "资料摘录", line.strip()
    words = set(_WORDS.findall((item["title"] + " " + item["excerpt"]).lower()))
    hints = ([cue] if cue else []) + [label for label, terms in _ACTIONS.items() if not words.isdisjoint(terms)]
    if hints:
        return "关键词提示", item["kind"] + "提及" + "、".join(hints[:3]) + "。"
    return "待补充", "暂无中文简介，请查看原文。"


def describe(item, description):
    title, text = item["title"], item["excerpt"]
    if item["source"] == "Hacker News":
        title, text = text, title
    domain, cue = classify(description, title, text)
    source, text = _intro(item, description, cue)
    brief = " ".join(text.split())
    return dict(item, domain=domain, intro_source=source,
                intro_zh=brief[:139]+"…" if len(brief) > 140 else brief)
