"""Local report catalog and the small set of resources served on loopback."""
from datetime import date
from html import unescape
import re


# Dated research folders are discovered at render time. Editorial details are optional.
FEATURES = {
    "2026-12-23-community": (
        "studies", "AI 讨论助手，用户愿意为什么付费？",
        "对照 5 款产品的收入、推广方式和平台限制，再看 ReelPreflight 的跟进自测。",
        "RedditGrow X Reddit 社区 回复 预约 获客 订阅 商机 访谈",
        {"收入对照": "#money", "收入计算器": "#cost", "自测记录": "#run"}),
    "2026-12-23-fieldwork": (
        "lab", "10 款独立产品的定价与获客",
        "从首批客户和推广渠道，回到 ComfyUI 批量视频验证。另看剪后字幕、GLB 和开源线索。",
        "ReelPreflight GitHub SRT 剪辑 字幕复核 访谈 TrustMRR 赚钱",
        {"产品拆解": "#cases", "字幕与开源": "#repo", "英文草稿": "#outreach", "盲测答案": "#test"}),
    "2026-12-22-ai-video": (
        "studies", "生成了 20 个镜头，哪些能交给剪辑？",
        "逐步核对计划、出片、选片和交付。梳理付费证据、免费替代和停止条件。",
        "AI 视频 ReelPreflight ComfyUI 调研 质检 视频批量",
        {"付费证据": "#money", "验证设计": "#test", "来源索引": "#sources"}),
    "2026-12-22-lab": (
        "lab", "三款 AI 视频选片工具实测",
        "对照 LetzAI、Circle Take 和 Video Swarm 的操作截图，以及它们如何处理漏片和重复版本。",
        "ReelPreflight 竞品 界面 设计 工作流",
        {"界面走查": "#tour", "同镜对照": "#cases", "产品取舍": "#design"}),
    "2026-12-22-radar": (
        "lab", "独立产品怎么赚到第一笔钱？",
        "拆解早期付费案例和获客动作，再从 GitHub 仓库找值得追问的需求。",
        "Tally 商机雷达 收入 赚钱 开源 项目",
        {"首单案例": "#money", "仓库观察": "#repo", "验证实验": "#test"}),
}
FIELDWORK = "2026-12-23-fieldwork"
LAB = "2026-12-22-lab"
TOOLS = [
    ("followup.html", "讨论跟进工作台",
     "整理自己的匿名笔记、记录承诺日期、核对英文草稿。内含 6 条虚构演练。", "ReelPreflight Codex AI 获客"),
    (f"research/{FIELDWORK}/sample/index.html", "ReelPreflight 英文盲测",
     "用 20 个镜头和 23 个虚构文件练习交付核对。练习页不含答案。", "样例 CSV 验证 Night Shift"),
]
FOLDER = re.compile(r"(\d{4}-\d\d-\d\d)-[a-zA-Z0-9_-]+")
MARKET = re.compile(r"market-(\d{4}-\d\d-\d\d)\.md")


def dated(pattern, name):
    match = pattern.fullmatch(name)
    if match:
        try:
            return date.fromisoformat(match[1]).isoformat()
        except ValueError:
            pass
    return None


def plain_file(root, relative):
    """Only use known relative names and reject redirects through symlinks."""
    path = root / relative
    if path.is_file() and path.resolve() == root.resolve() / relative:
        return path
    return None


def catalog(root):
    rows = []
    for path in sorted((root / "research").glob("*/index.html")):
        key = path.parent.name
        day = dated(FOLDER, key)
        target = path.relative_to(root).as_posix()
        if not day or not plain_file(root, target):
            continue
        if key in FEATURES:
            section, title, summary, words, anchors = FEATURES[key]
        else:
            with path.open(encoding="utf-8", errors="replace") as reader:
                match = re.search(r"<title[^>]*>(.*?)</title>", reader.read(8192), re.I | re.S)
            title = unescape(match[1]).strip()[:120] if match else key
            section, summary, words, anchors = "studies", "新收录的专题研究", key, {}
        rows.append(dict(section=section, title=title, summary=summary, words=words,
                         links=anchors, path=target, date=day))
    for path in (root / "reports").glob("market-*.md"):
        day = dated(MARKET, path.name)
        if not day or not plain_file(root, path.relative_to(root)):
            continue
        body = path.read_text(encoding="utf-8")
        lines = [s.strip() for s in body.splitlines() if s.strip()]
        if lines:
            rows.append(dict(section="studies", date=day, title=lines[0].lstrip("# "),
                             summary=lines[1] if len(lines)>1 else "市场调研", body=body))
    for target, title, summary, words in TOOLS:
        if plain_file(root, target):
            rows.append(dict(section="toolkit", title=title, summary=summary,
                             path=target, date="2026-12-23", words=words))
    return sorted(rows, key=lambda row: row["date"], reverse=True)


# Never serve arbitrary siblings, drafts, private data or test executables.
ASSETS = {
    "2026-12-22-ai-video": "plan.csv outputs.csv reviews.csv expected.csv interviews.csv evidence.csv",
    "2026-12-22-radar": "cases.csv github.json",
    "2026-12-23-community": "sources.csv pilot.csv",
    FIELDWORK: ("cases.csv subtitle/source.srt subtitle/kept-seconds.csv subtitle/review.csv "
                "outreach.md sample/index.html sample/shot-list.csv sample/outputs.csv answer-key.csv "
                "interviews.csv reelpreflight-sample.zip"),
    LAB: " ".join("results/"+name for name in (
        "letz-missing.csv reshoots.md swarm-copy.json letz-new.json plan.csv outputs.csv reviews.csv "
        "expected.csv files.json circle-controls.json circle-takes.csv base.fcpxml window.fcpxml "
        "double.fcpxml letz-filters.json letz-continuity.csv letz-prints.csv swarm.json swarm-batch.json"
    ).split())+" "+" ".join("shots/"+name+".jpg" for name in (
        "ct-bin ct-double ct-first ct-lower ct-pair ct-print ct-raw ct-reopened ct-review ct-trim ct-wipe "
        "le-compare le-mapped le-raw le-reviewed vs-after vs-copied vs-first vs-focus vs-grid vs-marked vs-results"
    ).split()),
}
TYPES = {".html":"text/html", ".jpg":"image/jpeg", ".csv":"text/csv", ".json":"application/json",
         ".md":"text/plain", ".fcpxml":"application/xml", ".srt":"text/plain", ".zip":"application/zip"}


def resource(root, url):
    match = re.fullmatch(r"/research/([^/]+)/(.+)", url)
    if not match:
        return None
    folder, name = match.groups()
    if not dated(FOLDER, folder) or (name!="index.html" and name not in ASSETS.get(folder,"").split()):
        return None
    path = plain_file(root, url[1:])
    if not path:
        return None
    body = path.read_bytes()
    if path.suffix == ".html":
        # Old local-file links must not expose the database, code or sibling projects.
        html = body.decode("utf-8")
        home = "/app/" if (root / "frontend/dist/index.html").is_file() else "/"
        for old, new, label in [
            ("../../data/validation.json", "/#validation", "12 月 22 日 09:05 的本地统计（查看最新汇总）"),
            ("../../intel/reelpreflight.json", "/#outreach", "24 条专项线索（获客中心）"),
            ("../../reports/research.json", "/#needs", "242 条需求记录（需求库）"),
            ("../../../takepilot/PLAN.md", "/#validation", "原验证计划（查看验证中心）"),
            ("../../../takepilot/public/index.html", "/#validation", "现有英文演示（入口见验证中心）"),
            ("../../reports/index.html", "/#research", "返回研报库"),
            ("audit.py", "#proof", "核对脚本仅在离线目录提供"),
        ]:
            target = home + new[1:] if new.startswith("/#") else new
            html = re.sub(r'href="'+re.escape(old)+r'">[^<]*</a>',f'href="{target}">{label}</a>',html)
        if home == "/app/":
            html = html.replace('href="../../followup.html"', 'href="/app/#followup"')
        body = html.encode("utf-8")
    return body, TYPES[path.suffix]
