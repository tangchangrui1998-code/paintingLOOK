"""Local GitHub discovery. Repository counters never become customer records."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
import re
from urllib.parse import urlencode

from .domain_queries import selected
from .sources import fetch

API = "https://api.github.com"
BJ = timezone(timedelta(hours=8))
NAME = re.compile(r"[\w-]+/(?!\.{1,2}$)[\w.-]+", re.ASCII)
TOPICS = {
    "批量与自动化": r"\b(batch|bulk|automate|automation|scheduled|multiple files)\b|批量|定时",
    "导入与导出": r"\b(import|export|convert|conversion|csv|svg|pdf)\b|导[入出]|格式转换",
    "运行与恢复": r"\b(crash\w*|retry|resume|recover\w*|stuck|freeze\w*|timeout)\b|卡死|崩溃|恢复",
    "速度与资源": r"\b(slow|speed|latency|memory|performance|faster|vram|oom)\b|性能|延迟|内存|显存",
    "安装与平台": r"\b(windows|macos|linux|install\w*|ubuntu|wayland|arm64)\b|安装|兼容",
    "多语言": r"\b(i18n|translate|localization|translation|chinese)\b|翻译|汉化|中文",
    "本地与离线": r"\b(offline|self-host\w*|local model|local only)\b|离线|本地部署",
}
POOLS = [('高星新项目', '>=500', 'stars', 30), ('小众高 Fork', '30..499', 'forks', 20)]


def clean(text):
    # No bodies, logs or logins. Hide potentially sensitive titles wholesale.
    text = ' '.join((text or '').split())
    if re.search(r'@|https?://|(?:/Users/|/home/|[a-z]:\\)|(?:\d+\.){3}\d+|[a-z0-9_-]{32,}|api[_ -]?key|token|password', text, re.I):
        return '内容已隐藏，点击查看原文'
    return text[:160]


def sample(items, now):
    """Count distinct accounts in the returned *sample*, not independent buyers."""
    groups = defaultdict(list)
    counts = {'issues': 0, 'prs': 0, 'closed': 0, 'capped': len(items) == 60}
    seen = set()
    for item in items:
        user = item.get('user') or {}
        number = int(item['number'])
        created = datetime.fromisoformat(item['created_at'].replace('Z', '+00:00'))
        if (number in seen or user.get('type') != 'User' or not user.get('id')
                or user.get('login','').endswith('[bot]') or not now-timedelta(days=30) <= created <= now):
            continue
        seen.add(number)
        pr = 'pull_request' in item
        if item['state'] != 'open':
            if not pr:
                counts['closed'] += 1
            continue
        counts['prs' if pr else 'issues'] += 1
        title = clean(item.get('title'))
        topic = next((k for k,v in TOPICS.items() if re.search(v, title, re.I)), None)
        if topic:
            groups[topic].append((user['id'], dict(pr=pr, title=title, number=number,
                                                   day=str(created.astimezone(BJ).date()))))
    counts['topics'] = []
    for topic, hits in groups.items():
        # Prefer evidence from multiple accounts over five posts by the same author.
        authors = {uid for uid,_ in hits}
        askers = {uid for uid,h in hits if not h['pr']}
        builders = {uid for uid,h in hits if h['pr']}
        counts['topics'].append(dict(topic=topic, accounts=len(authors), askers=len(askers),
                                     builders=len(builders), links=[h for _,h in hits]))
    counts['topics'].sort(key=lambda t: (-t['askers'], -t['builders']))
    return counts


def read(path, default):
    return json.loads(path.read_text(encoding='utf8')) if path.exists() else default


def search(pool, day, get, domain="all"):
    label, stars, sort, size = pool
    q = f'created:{day-timedelta(days=29)}..{day} stars:{stars} fork:false archived:false is:public'
    if domain != 'all':
        term = 'video OR ComfyUI OR ffmpeg' if domain == '视频与剪辑' else selected(domain)[0].issue
        q = f'{term} in:name,description {q}'
    result = get(API+'/search/repositories?'+urlencode(dict(q=q,sort=sort,order='desc',per_page=size)))
    if (result['items'] == [] and result.get('total_count') == 0
            and result.get('incomplete_results') is False):
        return []
    if not result['items'] or result.get('incomplete_results'):
        raise ValueError('empty or incomplete search')
    records = []
    for r in result['items']:
        name = r['full_name']
        if not NAME.fullmatch(name) or r.get('fork') or r.get('archived') or r.get('private'):
            continue
        records.append(dict(id=int(r['id']), name=name, stars=int(r['stargazers_count']),
                            forks=int(r['forks_count']), created=r['created_at'][:10],
                            license=(r.get('license') or {}).get('spdx_id') or '待核对',
                            intro=clean(r.get('description')), language=r.get('language') or '其他',
                            pool=label, day=str(day)))
    if not records:
        raise ValueError('no public repositories')
    return records


def latest(folder, day):
    return next((read(p,{}) for p in sorted(folder.glob('????-??-??.json'), reverse=True)
                 if p.stem <= str(day)), {})


def capture(root, now, write, get=fetch, *, domain="all"):
    """One file per Beijing day. Carry stale pools with their original dates."""
    day = now.astimezone(BJ).date()
    folder = root/'data/scout'
    path = folder/f'{day}.json'
    today = read(path, {})
    snapshot = today or latest(folder, day)
    previous = snapshot.get('repos', [])
    previous_by_id = {row['id']:row for row in previous}
    prior_scopes = snapshot.get('scope_ids', {})
    previous_ids = set(prior_scopes.get(domain, ())) if prior_scopes else set(previous_by_id)
    problems, fresh, stale = [], {}, {}
    succeeded = False
    watch = read(root/'intel/watch.json', [])
    with ThreadPoolExecutor(max_workers=4) as workers:
        queries = [(pool[0],workers.submit(search,pool,day,get,domain)) for pool in POOLS]
        for label,query in queries:
            try:
                rows = query.result()
                # Explicit zero matches is a successful refresh of this pool.
                succeeded = True
                for row in rows:
                    fresh[row['id']] = row
            except Exception as exc:
                problems.append(label+' · '+type(exc).__name__)
                stale.update({r['id']:r for r in previous if r['pool']==label and r['id'] in previous_ids})
        # Two watchlist slots and two rotating slots per pool. Cap anonymous API use.
        targets = [r for r in fresh.values() if r['name'] in watch][:2]
        for label,*_ in POOLS:
            pool = [r for r in fresh.values() if r['pool']==label and r not in targets]
            pool.sort(key=lambda r: previous_by_id.get(r['id'],{}).get('sample',{}).get('day',''))
            targets.extend(pool[:2])
        tasks = [(r,workers.submit(get,API+'/repos/'+r['name']+
                  '/issues?state=all&sort=created&direction=desc&per_page=60')) for r in targets]
        for row,task in tasks:
            try:
                row['sample'] = dict(sample(task.result(),now),day=str(day))
            except Exception as exc:
                problems.append(row['name']+' · '+type(exc).__name__)
    for key,row in fresh.items():
        old = previous_by_id.get(key,{}).get('sample')
        if old and 'sample' not in row:
            row['sample'] = old
    if succeeded:
        # Replace only this query's sample. A second domain must not displace
        # the morning run, or count a shared repository twice.
        scopes = today.get('scope_ids', {})
        if today and not scopes:
            scopes['all'] = list(previous_by_id)
        batch = {**stale, **fresh}
        scopes[domain] = list(batch)
        retained = {key:previous_by_id[key] for name, ids in scopes.items()
                    if name != domain for key in ids if key in previous_by_id}
        records = list({**retained, **batch}.values())
        write(path, json.dumps(dict(repos=records, scope_ids=scopes), ensure_ascii=False))
    status = dict(attempt=now.astimezone(BJ).isoformat(timespec='seconds'), problems=problems, domain=domain,
                  sampled=len(fresh), checked=sum('sample' in r and r['sample']['day']==str(day)
                                                   for r in fresh.values()))
    receipts = read(folder/'status.json', {}).get('by_domain', {})
    receipts[domain] = status
    write(folder/'status.json', json.dumps(dict(status, by_domain=receipts),ensure_ascii=False))
    return status


def load(root, day, check):
    folder = root/'data/scout'
    repos = latest(folder,day).get('repos',[])
    summaries = read(root/'intel/repo-zh.json', {})
    history = {}
    for r in repos:
        if not NAME.fullmatch(r['name']):
            raise ValueError('invalid repository')
        # IDs survive a rename and prevent reusing a description for a new owner/name pair.
        r['introZh'] = summaries.get(str(r['id']), {}).get('summary', '').strip()
        for n in (1,7,14):
            d = date.fromisoformat(r['day'])-timedelta(days=n)
            if d not in history:
                history[d] = {x['id']:x for x in read(folder/f'{d}.json',{}).get('repos',[])
                              if x['day']==str(d)}
            old = history[d].get(r['id'])
            for key in ('stars','forks'):
                r[key+str(n)] = r[key]-old[key] if old else None
        if r['stars14'] is not None and r['stars7'] is not None:
            r['accel'] = 2*r['stars7']-r['stars14']
    income = {}
    for path in sorted((root/'intel/income').glob('????-??-??.json')):
        if date.fromisoformat(path.stem)>day:
            continue
        for row in read(path,[]):
            for field in ('name','area','title','amount','basis','design','path','limits','test'):
                if not isinstance(row[field],str) or not row[field].strip():
                    raise ValueError('incomplete case')
            if not row['urls'] or not all(check(url) for url in row['urls']):
                raise ValueError('case requires sources')
            income[row['name']]=dict(row, recorded=path.stem)
    return dict(repos=repos, income=list(income.values()), status=read(folder/'status.json',{}))
