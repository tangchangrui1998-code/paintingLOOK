"""Read-only, deterministic suggestions for which public evidence to verify next."""
from collections import defaultdict
from datetime import timedelta
import re
from urllib.parse import urlsplit

from .reddit_links import target_links


def _topic(key, title, question, *patterns):
    # Match a task AND its context, not just a product name or category.
    return key, title, question, tuple(re.compile(p, re.I) for p in patterns)


# Specific tasks win over broader ones. A record can support only one suggestion.
_TOPICS = {
    "视频与剪辑": (
        _topic("subtitle-name", "字幕文件名保留语言标识", "另存、截短文件名后，还能自动匹配语言和视频吗？",
               r"字幕|subtitles?|\bsrt\b", r"语言|language|locale", r"文件名|后缀|file ?name|suffix"),
        _topic("subtitle-burn", "字幕烧录与样式预览", "同一份字幕在预览和烧录成片中，哪些样式会变？",
               r"字幕|subtitles?|captions?", r"烧录|内嵌样式|burn[ -]?(?:ed|ing)?[ -]?in|hardcode"),
        _topic("subtitle-batch", "多份字幕批量翻译", "批量翻译后，还要逐个打开文件做哪些操作？",
               r"字幕|subtitles?|\bsrt\b", r"批量|多份|batch|bulk", r"翻译|translat"),
        _topic("subtitle-ocr", "字幕识别中的字符错误", "哪些语言和字符最常需要逐行修正？",
               r"字幕|subtitles?", r"\bocr\b|光学识别", r"重音|变音|字母|字符|标点|accent|letter|punctuation|识别成"),
        _topic("subtitle-sync", "字幕与音画时间对齐", "剪辑或换轨后，在哪一步开始错位？",
               r"字幕|subtitles?|captions?|\bsrt\b", r"不同步|错位|对齐|同步导出|out of sync|resync|drift"),
        _topic("asset-sort", "素材库的排序与筛选", "复现一次找素材的过程，哪种排序或筛选节省时间最多？",
               r"素材|资产|assets?|media library", r"排序|筛选|过滤|sorting|sort by|filter"),
        _topic("frame-size", "渲染前校验画面尺寸", "哪些不合规的宽高能在渲染开始前发现？",
               r"尺寸|宽高|分辨率|resolution|dimensions?", r"超限|非法|不匹配|倍数|报错|invalid|mismatch|must be"),
        _topic("gpu-memory", "视频生成的显存分配与释放", "记录一轮生成的峰值显存，在哪一步必须降分辨率或分段？",
               r"显存|\bvram\b|out of memory|gpu memory", r"不足|预留|占用|挤占|撑满|卸载|上限|分配|释放|驻留|耗尽|out of memory|reserve|leak|allocat|overflow"),
        _topic("credits", "生成重试消耗额度", "最近一次交付有多少额度花在无法使用的片段上？",
               r"积分|额度|credits?", r"耗尽|重试|反复|用尽|失败|退回|retries|retry|failed|ran out"),
    ),
    "音频与语音": (
        _topic("record-space", "磁盘写满后的录音保全", "磁盘写满后，已有录音能否完整恢复？",
               r"录音|音轨|recording|track", r"磁盘.*(?:满|不足)|disk.*(?:full|out of space)|no space left"),
        _topic("device-change", "录音设备断开与切换", "拔出麦克风后，状态、提示和实际录音是否一致？",
               r"录音|麦克风|recording|audio device|microphone", r"断开|切换|拔出|unplug|device changed|disconnect"),
        _topic("speech-model", "语音识别模型与语言支持", "现有模型不支持哪些语言，切换引擎的成本有多高？",
               r"语音识别|识别模型|speech recognition|transcription", r"语言|接口|后端|新.*模型|选项|language|model support"),
        _topic("speech-proof", "转写文本校对与纠错", "一段录音的转写稿需要人工复核和改正多少处？",
               r"转写|转录|transcri", r"错误|纠错|校对|错字|hallucinat|mistakes?|inaccurate|proofread"),
    ),
    "AI 与自动化": (
        _topic("cancel", "取消工作流后任务仍在执行", "取消父任务后，哪些子任务仍在运行或产生费用？",
               r"工作流|执行|workflow|execution", r"取消|cancel", r"仍|继续|未停|still|keeps? |continue|does not abort"),
        _topic("localize", "工作流编辑器的界面翻译缺失", "切换语言后仍显示英文的操作，哪一项最容易引起误解？",
               r"编辑器|editor|workflow", r"未翻译|固定英文|硬编码英文|hardcoded english|untranslated"),
        _topic("workflow-retry", "工作流失败后的断点恢复", "上一次失败后，哪些步骤需要重做或重复付费？",
               r"工作流|执行|workflow|execution", r"重试|断点|恢复执行|resum|retry|retries|restart from"),
    ),
    "文档与数据": (
        _topic("pdf-text", "PDF 编辑后文字丢失或重复", "编辑后文字从哪一步起异常，换字体或导出后能否复现？",
               r"pdf", r"编辑|editor|editing", r"文字|文本|字符|\btext\b|characters?",
               r"丢失|消失|重复|\bloses?\b|lost|missing|disappear|duplicate"),
        _topic("number-format", "表单数字格式与精度", "跨区域填写数字后，原值与显示值有哪些差异？",
               r"数字字段|数字表单|number fields?|numeric fields?", r"小数|格式|负数|decimal|format|negatives?"),
        _topic("spreadsheet-import", "表格导入时的格式损失", "原始文件有哪些列在导入后需要手工修复？",
               r"表格|excel|spreadsheet|\bcsv\b", r"导入|import", r"格式|丢失|错误|format|lost|incorrect"),
    ),
    "图像与设计": (
        _topic("stroke", "矢量描边与输出不一致", "对照画布和实际输出，描边尺寸、颜色或位置有哪些差异？",
               r"描边|strokes?", r"偏移|不一致|doesn.t match|pixel off|misalign|incorrect"),
        _topic("background", "图片背景移除与边缘处理", "哪些边缘或材质仍需要逐张手工修图？",
               r"抠图|去背景|背景移除|remove background|background remov", r"手动|失败|异常|边缘|fail|bug|edge|manual"),
    ),
    "开发与运维": (
        _topic("deploy-config", "部署时配置未生效", "哪些参数在本地有效，到容器或部署环境后失效？",
               r"容器|部署|compose|container|deploy", r"变量|配置|variables?|config|profiles?", r"未生效|缺失|忽略|not injected|missing|omit|ignored"),
        _topic("logs", "跨服务日志排查", "复盘一次故障，关联不同服务的日志花了多久？",
               r"日志|logs?", r"多个服务|跨服务|聚合|multiple services|per service|aggregat"),
    ),
    "运营与商业": (
        _topic("shipping-state", "结算地址的地区校验", "选不同国家和地区时，哪些必填规则阻止了下单？",
               r"地址|配送|shipping|address", r"省份|地区|\bstate\b", r"校验|必填|validat|required"),
        _topic("order-totals", "订单金额与舍入差异", "按原税率和币种重算历史订单，有多少差额需要对账？",
               r"订单|\borders?\b", r"总额|金额|totals?", r"舍入|四舍五入|小数|rounds?|rounding|decimal|half up"),
        _topic("billing", "重复扣款与退款核对", "用户通过什么记录发现重复扣款，退款需要几次联系？",
               r"重复扣款|重复收费|charged twice|double.charg|duplicate (?:billing|charges?)"),
    ),
}
_BATCH = _topic("batch", "批量任务的排队与核对", "最近一次跑批后，如何逐项确认哪些结果可用、哪些需补跑？",
                r"批量|无人值守|通宵|batch|overnight|unattended", r"排队|队列|漏片|重名|漏掉|缺失|中断|补跑|queue|missing|overwrite|resume")

_BLOCKED = re.compile(r"崩溃|卡死|无法|丢失|中断|失败|耗尽|损坏|卡在|消失|撑满|"
                      r"\b(?:crash\w*|lost|loses?|stuck|fail(?:ed|ure|s)?|freezes?|cannot|can't|data loss)\b", re.I)


def _text(row):
    # A HN story headline says little about an individual comment.
    body = row["excerpt"].partition("\n费用证据 · ")[0].removeprefix("事实摘要 · ")
    if row["kind"] == "公开讨论" and row["source"] == "Hacker News":
        return body
    if row["kind"] == "需求证据":
        # Archive titles are broad topic labels (e.g. 显存与速度), not headlines.
        return ("字幕 " if row["title"] == "字幕排版与交付" else "") + body
    return row["title"] + "\n" + body


def payment(row):
    # Use only structured editorial labels or a first-person quote already
    # checked against the original by ai.policy. Never infer intent from pricing.
    if row["kind"] == "需求证据":
        label = row["excerpt"].partition("\n费用证据 · ")[2]
        if label == "已有支出":
            return "expense"
        if label == "愿考虑付费":
            return "intent"
    if (row.get("analysis") or {}).get("payment") == "自述已有支出，待核实":
        return "reported"
    return ""


def _cost(row):
    return bool(payment(row))


def _thread(row):
    url = row["url"]
    if row["source"] == "Reddit":
        try:
            return target_links(url)[0]
        except ValueError:
            pass
    if row["source"] == "Hacker News" and row["kind"] == "公开讨论" and row["title"].strip():
        # Story id is absent from the local corpus. Collapse matching headlines
        # conservatively rather than reward multiple comments from one story.
        return "hn:" + " ".join(row["title"].casefold().split())
    parts = urlsplit(url)
    if parts.hostname in ("github.com", "www.github.com"):
        return "github:" + parts.path.casefold().rstrip("/")
    return url.partition("#")[0].rstrip("/")


def _distinct(rows):
    """Keep one representative per thread or repeated text, independent of input order."""
    seen = set()
    for row in rows:
        text = _text(row)
        keys = {("thread", _thread(row)), ("content", " ".join(text.casefold().split())),
                ("url", row["url"].rstrip("/"))}
        if row["kind"] == "GitHub 议题" and len(row["title"].strip()) >= 24:
            keys.add(("headline", " ".join(row["title"].casefold().split())))
        if seen.isdisjoint(keys):
            yield row
        seen.update(keys)


def _unit(row):
    # Keep all issue links visible, but cap same-day bursts from one project.
    if row["source"] == "GitHub":
        path = urlsplit(row["url"]).path
        repo = re.match(r"/([^/]+/[^/]+)/(?:issues|discussions)/", path)
        if repo:
            return (repo[1].casefold(), row["date"])
    return row["id"]


def _group(domain, topic, items, today):
    key, title, question, _ = topic
    sources = len({x["source"] for x in items})
    units = [(_unit(x), x) for x in items]
    count = len({unit for unit, _ in units})
    # The body of a GitHub issue often contains irrelevant reproduction steps
    # and negative assertions. Count obstacle words only in its headline.
    blocked = len({unit for unit, x in units if _BLOCKED.search(
        x["title"] if x["kind"] == "GitHub 议题" else _text(x))})
    money = len({unit for unit, x in units if _cost(x)})
    cutoff = (today - timedelta(days=6)).isoformat()
    recent = len({unit for unit, x in units if x["date"] >= cutoff})
    factors = [
        ("重复出现", min(30, count * 6), 30, f"按 {count} 条计分，每条 6 分"),
        ("来源广度", min(15, (sources - 1) * 8), 15, f"涉及 {sources} 个平台，从第二个平台起每个加 8 分"),
        ("任务受阻", min(20, blocked * 10), 20, f"{blocked} 条命中失败、丢失等词，每条 10 分"),
        ("费用线索", min(20, money * 10), 20, f"{money} 条有支出自述或考虑付费的标记，每条 10 分"),
        ("近期出现", min(15, recent * 5), 15, f"近 7 天有 {recent} 条，每条 5 分"),
    ]
    caveat = "仅来自一个平台，需排查同一缺陷的重复报告。" if sources == 1 else "跨平台描述相似，需核实是否为同一任务。"
    if count < len(items):
        caveat += "同一仓库同日记录合并计分。"
    caveat += "需核实费用对应的产品和用途。" if money else "尚无明确支出或试价意愿的标记。"
    return dict(key=domain + "/" + key, title=title, domain=domain, next_step=question, caveat=caveat,
                score=sum(f[1] for f in factors), ids=[x["id"] for x in items],
                factors=[dict(label=label, points=p, maximum=m, reason=r) for label, p, m, r in factors])


def _topics(domain):
    topics = _TOPICS.get(domain, ())
    return (_BATCH, *topics) if domain in ("视频与剪辑", "AI 与自动化") else topics


def topic_keys(domain):
    return {domain + "/" + topic[0] for topic in _topics(domain)}


def grouped(rows, today):
    """Yield representative records, including singletons for saved monitors."""
    groups = defaultdict(list)
    for row in rows:
        if (row["kind"] not in ("需求证据", "GitHub 议题", "公开讨论") or row["stage"] == "ignored"
                or row["date"] > str(today)):
            continue
        domain = row["domain"]
        text = _text(row)
        for topic in _topics(domain):
            if all(pattern.search(text) for pattern in topic[-1]):
                groups[domain, topic].append(row)
                break

    def priority(row):
        return (_cost(row), row["stage"] == "research", row["date"], row["id"])

    for (domain, topic), matches in groups.items():
        yield domain, topic, list(_distinct(sorted(matches, key=priority, reverse=True)))


def build(rows, today):
    """Group a scoped public selection. No model calls or writes to the review queue."""
    results = [_group(domain, topic, items, today) for domain, topic, items in grouped(rows, today)
               if len(items) >= 2]
    return sorted(results, key=lambda g: (-g["score"], -len(g["ids"]), g["key"]))
