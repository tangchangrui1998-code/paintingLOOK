"""Read only public feeds. A result is a lead for review, not a validated need."""
import html
import json
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def fetch(url, as_json=True):
    req = Request(url, headers={"User-Agent": "OpportunityRadar/1.0 (AI video research)"})
    with urlopen(req, timeout=22) as response:
        data = response.read(8_000_001)
    if len(data) > 8_000_000:
        raise ValueError("response too large")
    return json.loads(data) if as_json else data


def plain(text):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text or "")).split())


def github(since):
    repo = ("repo:Comfy-Org/ComfyUI repo:Comfy-Org/ComfyUI_frontend "
            "repo:Kosinkadink/ComfyUI-VideoHelperSuite repo:Wan-Video/Wan2.2")
    params = {"q": f"is:issue {repo} created:>={since.date()} video in:title,body",
              "sort": "created", "order": "desc", "per_page": 100}
    result = fetch("https://api.github.com/search/issues?" + urlencode(params))
    items = []
    for row in result["items"]:
        if "pull_request" in row or (row.get("user") or {}).get("type") == "Bot":
            continue
        # Avoid collecting system logs, attached workflow dumps or local file paths.
        body = re.split(r"```|### (?:Logs|System Information|Stack Trace|Workflow)|Traceback \(",
                        row.get("body") or "", flags=re.I)[0]
        body = re.sub(r"(?i)\b[A-Z]:\\\S+|/(?:home|Users)/\S+|https?://\S+", "", body)
        items.append((row["html_url"], row["created_at"], row["title"], plain(body), row["state"]))
    limited = result["incomplete_results"] or result["total_count"] > len(result["items"])
    return items, "搜索结果可能截断" if limited else "公开 Issues"


def hn(since):
    items = []
    for query in ("AI video", "ComfyUI", "video generation"):
        params = {"query": query, "tags": "comment", "hitsPerPage": 100,
                  "numericFilters": f"created_at_i>{int(since.timestamp())}"}
        result = fetch("https://hn.algolia.com/api/v1/search_by_date?" + urlencode(params))
        for row in result["hits"]:
            text = plain(row["comment_text"])
            if re.search(r"\b(ai.video|video generation|generat.{0,12}video|comfyui|kling\b|seedance|veo [23]|text.to.video|image.to.video|ai.film)", text, re.I):
                items.append(("https://news.ycombinator.com/item?id=" + str(row["objectID"]),
                              row["created_at"], row.get("story_title") or text[:90], text, ""))
    return items, "Algolia 评论抽样，3 组关键词各最多 100 条"


def producthunt(since):
    feed = ET.fromstring(fetch("https://www.producthunt.com/feed", False))
    items = []
    entries = feed.findall("{*}entry")
    if not entries:
        raise ValueError("empty feed")
    for entry in entries:
        title = entry.findtext("{*}title", "")
        body = plain(entry.findtext("{*}content", "")).split("Discussion | Link")[0].strip()
        if re.search(r"\b(video|filmmaking|films?|storyboards?|footage|dubbing|shorts|reels)\b", title+" "+body, re.I):
            items.append((entry.find("{*}link").get("href"), entry.findtext("{*}published"),
                          title, body, ""))
    return items, "最新 Atom 列表，仅作竞品线索"


SOURCES = {"GitHub": github, "Hacker News": hn, "Product Hunt": producthunt}
