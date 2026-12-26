"""Build the offline dashboard and optionally the separate reviewed mirror."""
from datetime import datetime, timedelta
from collections import Counter
import json
import re

from ..common import ROOT, TZ, check_url, stamp, write
from ..collectors import feeds, scout
from ..collectors.forums import FORUMS
from ..store.evidence import valid_forum_origin
from . import intel, outreach, research_library
import validation


def _review(path):
    datetime.strptime(path.stem, "%Y-%m-%d")
    report = json.loads(path.read_text(encoding="utf8"))
    for key in ("decision", "coverage"):
        assert_text(report[key])
    if not isinstance(report["items"], list) or len(report["items"]) > 3:
        raise ValueError("expected 0–3 findings")
    for item in report["items"]:
        for key in ("topic", "problem", "alternative", "payment", "next"):
            assert_text(item[key])
        for key in ("name", "target", "domain"):
            if key in item and not isinstance(item[key], str):
                raise ValueError("invalid finding metadata")
        if item["verdict"] not in ("观察", "验证", "放弃"):
            raise ValueError("unknown verdict")
        if not isinstance(item["links"], list) or not item["links"]:
            raise ValueError("evidence required")
        for link in item["links"]:
            if not isinstance(link, list) or len(link) != 2:
                raise ValueError("invalid evidence")
            label, url = link
            assert_text(label)
            assert_text(url)
            check_url(url)
    # Reject non-finite numbers and malformed Unicode even in optional fields.
    json.dumps(report, allow_nan=False, ensure_ascii=False).encode("utf8")
    return dict(report, date=path.stem)


def load_reviews(folder, *, skipped=None):
    """The CLI validator stays strict. The workspace reports bad days individually."""
    reviews = []
    for path in sorted(folder.glob("????-??-??.json"), reverse=True):
        try:
            reviews.append(_review(path))
        except (OSError, ValueError, TypeError, LookupError, RecursionError, OverflowError):
            if skipped is None:
                raise
            # Report the affected date only. Never return file contents, paths or exception text.
            skipped.append(path.stem if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", path.stem)
                           else "无效日期")
    return reviews


def assert_text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected nonempty text")


def markdown(review):
    lines = ["# AI 视频创作者需求观察 · " + review["date"], review["decision"], review["coverage"]]
    for item in review["items"]:
        lines.extend(["## " + item["topic"] + " · " + item["verdict"], item["problem"],
                      "现有方案　" + item["alternative"], "付费证据　" + item["payment"],
                      "下一步　" + item["next"], " · ".join(f"[{k}]({v})" for k,v in item["links"])])
    return "\n\n".join(lines) + "\n"


def _report_data(db, now, root, ledger):
    """Shared facts for the offline export and the local app. No writes or network calls."""
    skipped = []
    reviews = load_reviews(root/"reviews", skipped=skipped)
    sources = feeds.receipts(db)
    leads = [dict(r) for r in db.execute("""
        SELECT * FROM leads WHERE published>=? AND published<=? ORDER BY published DESC""",
        (stamp(now-timedelta(days=90)), stamp(now))) if valid_forum_origin(r["source"], r["url"])]
    # Keep evidence from the web separate from unreviewed API matches.
    data = {"reviews": reviews, "sources": sources, "leads": leads,
            "generated": now.astimezone(TZ).strftime("%Y-%m-%d %H:%M")}
    if skipped:
        data["skipped_reviews"] = skipped
    data.update(ledger, clock=stamp(now))
    cases=root/'intel/reelpreflight.json'
    data['cases']=json.loads(cases.read_text(encoding='utf8')) if cases.exists() else []
    for case in data['cases']:
        check_url(case['url'])
    data['validation']=validation.cached(root/'data/validation.json')
    return data


def _workspace_data(data, root, discovery):
    # Keep local-only modules OUT of the separately generated mirror.
    return dict(data, outreach=outreach.queue(data), discovery=discovery,
                research=research_library.catalog(root))


def workspace(db, now, root=ROOT):
    """Return an on-demand projection of existing reports for the Vue workspace."""
    day = now.astimezone(TZ).date()
    ledger = intel.load(root/"intel", day, check_url)
    data = _report_data(db, now, root, ledger)
    return _workspace_data(data, root, scout.load(root, day, check_url))


def render(db, now, root=ROOT, *, finalize=False, ledger=None, discovery=None):
    """Return dates blocking publication before touching any export."""
    reports = root/"reports"
    if ledger is None:
        ledger = intel.load(root/"intel",now.astimezone(TZ).date(),check_url)
    data = _report_data(db, now, root, ledger)
    if data.get("skipped_reviews"):
        return data["skipped_reviews"]
    reviews, leads, sources = data["reviews"], data["leads"], data["sources"]
    write(reports/"weekly.md", intel.week(ledger))
    write(reports/"research.json", json.dumps(ledger,ensure_ascii=False,indent=2))
    # Test fixtures may supply just a standalone template.
    assets = root/'frontend/legacy' if (root/'frontend/legacy').is_dir() else root
    template = (assets/"dashboard.html.in").read_text(encoding="utf8")
    if (assets/"market.js").exists():
        template=template.replace("__MARKET__", (assets/"market.js").read_text())
    if (assets/"validation.js").exists():
        template=template.replace("__VALIDATION__", (assets/"validation.js").read_text())
    # Local-only discussion queue. Neither new drafts nor the UI go into the mirror.
    local = template
    if '__OUTREACH_TAB__' in template:
        local = local.replace('__OUTREACH_TAB__','<button id="outreach">获客中心</button>')
        for ext in ('css','js'):
            local = local.replace('__OUTREACH_'+ext.upper()+'__',(assets/('outreach.'+ext)).read_text(encoding='utf8'))
        template = template.replace('__OUTREACH_TAB__','').replace('__OUTREACH_CSS__','').replace('__OUTREACH_JS__','')
    if discovery is None:
        discovery = scout.load(root,now.astimezone(TZ).date(),check_url)
    for module in ('scout', 'research'):
        for ext in ('css','js'):
            tag = '__'+module.upper()+'_'+ext.upper()+'__'
            path = assets/(module+'.'+ext)
            local = local.replace(tag,path.read_text(encoding='utf8') if path.exists() else '')
            template = template.replace(tag,'')
    write(reports/'discovery.json',json.dumps(discovery,ensure_ascii=False,indent=2))
    payload = json.dumps(_workspace_data(data, root, discovery), ensure_ascii=False).replace("<", "\\u003c")
    write(reports/"index.html", local.replace("__DATA__", payload))
    daily = [x for x in leads if x["published"] >= stamp(now-timedelta(hours=24))]
    write(reports/"last24h.json", json.dumps(daily, ensure_ascii=False, indent=2))
    # Include late-indexed material even when the publication predates the daily window.
    cutoff = stamp(now-timedelta(hours=26))
    inbox = [x for x in leads if x["discovered"] >= cutoff and x["published"] >= stamp(now-timedelta(days=7))]
    write(reports/"inbox.json", json.dumps(inbox, ensure_ascii=False, indent=2))
    for review in reviews:
        write(reports/(review['date']+".md"), markdown(review))
    # Only a completed daily review can replace the last uploadable snapshot.
    # In particular, the preliminary collect and manual pulls cannot publish it.
    if finalize and reviews and reviews[0]['date'] == data['today']:
        # Opting into a local community feed does not publish its raw posts or receipts.
        mirror = dict(data, mirror=True, leads=[r for r in leads if r["source"] not in FORUMS], sources=[
            dict({k:v for k,v in r.items() if k not in ("domain", "last_success")},
                 detail=r["detail"] if r["ok"] else "采集失败，详情请在本机查看")
            for r in sources if r["source"] not in FORUMS])
        body = json.dumps(mirror, ensure_ascii=False).replace("<", "\\u003c")
        page = template.replace("__DATA__", body)
        page = page.replace("<head>", '<head><meta name="robots" content="noindex,nofollow">'
                            '<meta name="referrer" content="no-referrer">', 1)
        write(reports/"aliyun/index.html", "<!-- opportunity-radar-static-v1 -->\n" + page)
    print("Last 24h:", dict(Counter(x["source"] for x in daily)))
    print("90 days:", len(leads), "raw matches |", len(reviews), "reports")
    print(reports/"index.html")
    return []
