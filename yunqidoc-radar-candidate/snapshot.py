"""Parse data only. Never copy scripts, markup, links or arbitrary JSON into the site."""
from datetime import datetime, timedelta, timezone
from html import escape
import dashboard
import json
import re

BEIJING = timezone(timedelta(hours=8))
START = b'<script type="application/json" id="payload">'
SOURCE_MARK = b'<!-- opportunity-radar-static-v1 -->'
SITE_MARK = b'<!-- yunqidoc-radar-candidate-v1 -->'
LIMIT = 8 * 1024 * 1024
VERDICTS = ("观察", "验证", "放弃")
# Reject the whole text export on suspect strings. This is not a complete PII detector.
SUSPECT = re.compile(
    r'@|https?:|www\.|(?:\d+\.){3}\d+|[/\\](?:home|users)[/\\]|[a-z]:\\|'
    r'(?:\d[ -]?){10,}|[a-z0-9_-]{28,}|token|secret|authorization|password|'
    r'api[ _-]?key|private[ _-]?key|密钥|密码|口令|[\x00-\x08\x0b-\x1f]', re.I)


class Refused(Exception):
    """Only fixed, non-sensitive reason codes are emitted."""


def brief_text(s):
    if not isinstance(s, str) or not s.strip() or len(s)>700 or SUSPECT.search(s) or dashboard.clean(s)!=s:
        raise Refused('text_review_required')
    return escape(s)


def build(raw, profile, now):
    if (len(raw)>LIMIT or not raw.startswith(SOURCE_MARK)
            or not raw.rstrip().endswith(b'</html>') or raw.count(START)!=1):
        raise Refused('invalid_source')
    try:
        payload, end, _ = raw.split(START,1)[1].partition(b'</script>')
        d = json.loads(payload)
        generated = datetime.strptime(d['generated'],'%Y-%m-%d %H:%M').replace(tzinfo=BEIJING)
        day = generated.date().isoformat()
        reviews = d['reviews']
        if not end or d['mirror'] is not True or day != d['today'] or reviews[0]['date']!=day:
            raise Refused('unfinished_review')
        if not -timedelta(minutes=5) <= now-generated <= timedelta(hours=36):
            raise Refused('stale_source')
        if profile not in ('dashboard','counts','brief'):
            raise Refused('invalid_profile')
        metrics=[]
        for key,label in [('needs','需求记录'),('products','跟踪竞品'),('cases','相关讨论')]:
            if type(d[key]) is not list:
                raise Refused('invalid_source')
            metrics.append(f'<div><b>{len(d[key])}</b>{label}</div>')
        cards=[]
        last=None
        for review in reviews:
            stamp=datetime.strptime(review['date'],'%Y-%m-%d').date().isoformat()
            if last and stamp>=last:
                raise Refused('date_order')
            last=stamp
            items=review['items']
            if not isinstance(items,list) or len(items)>3:
                raise Refused('invalid_items')
            values=[i['verdict'] for i in items]
            if any(v not in VERDICTS for v in values):
                raise Refused('invalid_verdict')
            if len(cards) >= 14:
                continue
            summary='　'.join(f'{k} {values.count(k)}' for k in VERDICTS)
            content=''
            if profile=='brief':
                content='<h2>'+brief_text(review['decision'])+'</h2>'
                for item in items:
                    content+='<details><summary>'+brief_text(item['topic'])+'</summary>'
                    content+='<p>'+brief_text(item['problem'])+'</p></details>'
            cards.append(f'<article><header><strong>{stamp}</strong><span>{summary}</span></header>{content}</article>')
        if profile == 'dashboard':
            return generated.strftime('%Y-%m-%d %H:%M'),SITE_MARK+b'\n'+dashboard.render(d)
    except (ValueError, TypeError, IndexError, KeyError,RecursionError):
        raise Refused('invalid_source') from None
    label='汇总版' if profile=='counts' else '简报版'
    ts=generated.strftime('%Y-%m-%d %H:%M')
    page='''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>商机雷达 · 每日观察</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:5vh 5%;max-width:980px;background:#f2f6f5;color:#163d40;font:16px/1.65 system-ui,sans-serif}
section{border-radius:18px;background:#103f40;color:#fff;padding:clamp(18px,4vw,36px)}
small{letter-spacing:.14em;color:#8ce1c8}h1{margin:8px 0 0;font-size:28px}time{font-size:13px;color:#c8e3de}
main{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;font-size:13px;margin-top:24px}
b{font-size:26px;display:block}article{margin:16px 0;padding:20px;background:white;border:1px solid #d9e4e2;border-radius:14px;overflow-wrap:anywhere}
header{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px}span{font-size:14px;color:#067660}
h2{font-size:19px}details{padding:10px 0;border-top:1px solid #e0eeeb}summary{cursor:pointer}p{color:#466060}
</style></head><body>'''
    page+=f'<section><small>OPPORTUNITY RADAR</small><h1>商机雷达 · {label}</h1><time>北京时间 {ts} 生成</time>'
    page+='<main>'+''.join(metrics)+'</main></section><p>近期研判 · 最多 14 期</p>'+''.join(cards)+'</body></html>\n'
    return ts,SITE_MARK+b'\n'+page.encode()
