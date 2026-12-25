"""Build the offline dashboard and optionally the separate reviewed mirror."""
from datetime import datetime, timedelta
from collections import Counter
import json
import re

from .. import domestic
from ..common import ROOT, TZ, check_url, stamp, write
from ..collectors import scout
from . import intel, outreach, research_library
import validation


def load_reviews(folder):
    reviews = []
    for path in sorted(folder.glob("????-??-??.json"), reverse=True):
        datetime.strptime(path.stem, "%Y-%m-%d")
        report = json.loads(path.read_text(encoding="utf8"))
        for key in ("decision", "coverage"):
            assert_text(report[key])
        if not isinstance(report["items"], list) or len(report["items"]) > 3:
            raise ValueError("expected 0–3 findings")
        for item in report["items"]:
            for key in ("topic", "problem", "alternative", "payment", "next"):
                assert_text(item[key])
            if item["verdict"] not in ("观察", "验证", "放弃"):
                raise ValueError("unknown verdict")
            if not item["links"]:
                raise ValueError("evidence required")
            for label, url in item["links"]:
                assert_text(label)
                check_url(url)
        reviews.append(dict(report, date=path.stem))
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
    reviews = load_reviews(root/"reviews")
    sources = [dict(r) for r in db.execute("""
        SELECT * FROM runs WHERE id IN (SELECT max(id) FROM runs GROUP BY source)
        ORDER BY source""")]
    leads = [dict(r) for r in db.execute("""
        SELECT coalesce(s.url,l.url) AS url,l.source,l.published,l.title,l.excerpt,
               l.state,l.discovered,l.seen FROM leads l
        LEFT JOIN domestic_sources s ON s.lead_url=l.url
        WHERE l.published>=? AND l.published<=?
        AND NOT EXISTS (SELECT 1 FROM domestic_inactive WHERE identity='lead:' || l.url)
        ORDER BY l.published DESC""",
        (stamp(now-timedelta(days=90)), stamp(now)))]
    # Keep evidence from the web separate from unreviewed API matches.
    data = {"reviews": reviews, "sources": sources, "leads": leads,
            "generated": now.astimezone(TZ).strftime("%Y-%m-%d %H:%M")}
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


def _mirror_links(value):
    """A source may recur in a report citation or ledger, not just the lead list."""
    if isinstance(value, dict):
        return {key: _mirror_links(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_mirror_links(item) for item in value]
    if isinstance(value, str) and "https://" in value.lower():
        # Also sanitize citations embedded in a text excerpt or a Markdown link.
        return re.sub(r'https://[^\s<>"（）。，、)\]]+', lambda m: domestic.public_url(m[0]),
                      value, flags=re.I)
    return value


def render(db, now, root=ROOT, *, finalize=False, ledger=None, discovery=None):
    reports = root/"reports"
    if ledger is None:
        ledger = intel.load(root/"intel",now.astimezone(TZ).date(),check_url)
    data = _report_data(db, now, root, ledger)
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
        mirror = dict(data, mirror=True, sources=[
            dict(r, detail=r["detail"] if r["ok"] else "采集失败，详情请在本机查看")
            for r in sources])
        body = json.dumps(_mirror_links(mirror), ensure_ascii=False).replace("<", "\\u003c")
        page = template.replace("__DATA__", body)
        page = page.replace("<head>", '<head><meta name="robots" content="noindex,nofollow">'
                            '<meta name="referrer" content="no-referrer">', 1)
        write(reports/"aliyun/index.html", "<!-- domestic-radar-static-v1 -->\n" + page)
    print("Last 24h:", dict(Counter(x["source"] for x in daily)))
    print("90 days:", len(leads), "raw matches |", len(reviews), "reports")
    print(reports/"index.html")
