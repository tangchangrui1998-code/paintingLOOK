"""Project only the fields read by the frozen, read-only dashboard template."""
from base64 import b64encode
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from redaction import sensitive

TEMPLATE = Path(__file__).with_name('dashboard.template.html')
MASK = '〔内容已遮蔽〕'
# Mask entire fields, including surrounding words. No match values in logs.
PUBLIC_LINK = re.compile(
    r'https://(?:news\.ycombinator\.com/item\?id=[0-9]{1,12}'
    r'|github\.com/[a-zA-Z0-9_-]{1,39}/[a-zA-Z0-9_.-]{1,100}(?:/(?:issues|pull)/[0-9]{1,12})?/?'
    r'|www\.reddit\.com/r/[a-zA-Z0-9_]{1,32}/comments/[a-z0-9]{4,12}/?)')
REDDIT = re.compile(r'(https://www\.reddit\.com/r/\w{1,32}/comments/[a-z0-9]{4,12})/[\w-]*/?')
REDDIT_REPLY = re.compile(r'(https://www\.reddit\.com/r/\w{1,32}/comments/[a-z0-9]{4,12})/[\w-]+/([a-z0-9]{4,12})/?')
# Exact product destinations only. No dynamically learned hosts or URL parameters.
PRODUCT_HOSTS = frozenset('''boords.com elevenlabs.io flaviocopes.com frame.io higgsfield.ai
pika.art runwayml.com scanfile.online weydub.com www.adobe.com www.blackmagicdesign.com
www.capcut.com www.captions.ai www.contactsheetmaker.com www.descript.com www.ftrack.com
www.heygen.com www.iconik.io www.katalist.ai www.kive.ai www.kollaborate.tv www.krea.ai
www.ltx.studio www.opus.pro www.rask.ai www.submagic.co www.synthesia.io www.timebolt.io
www.topazlabs.com www.vozo.ai www.ziflow.com'''.split())
PRODUCT_PATHS = ('', '/', '/pricing', '/en/pricing', '/products/davinciresolve',
                 '/apps/video-contact-sheet-generator/', '/tools/batch-subtitle-quality-checker/',
                 '/tools/compare-subtitle-timing')
PRODUCT_URLS = frozenset('https://'+h+p for h in PRODUCT_HOSTS for p in PRODUCT_PATHS)
CHANNELS = 'direct reddit discord github forum x friend youtube unknown other'.split()
METRICS = 'visits started finished pricing signups testers yes_19 maybe no feedback'.split()


def clean(value):
    if not isinstance(value, str) or len(value) > 32000:
        raise ValueError()
    if sensitive(value):
        return MASK
    return value


def link(value):
    if not isinstance(value,str):
        raise ValueError()
    # Drop free-form Reddit title slugs. Never preserve arbitrary query strings.
    if value.startswith('https://github.com/') and any(
            sensitive(segment) for segment in value[19:].split('/')):
        return ''
    if value in PRODUCT_URLS:
        return value
    reply = REDDIT_REPLY.fullmatch(value)
    m = REDDIT.fullmatch(value)
    if reply:
        value = reply[1]+'/'
    elif m:
        value = m[1]+'/'
    if (not PUBLIC_LINK.fullmatch(value) or '..' in value or '/./' in value
            or re.search(r'(?i)secret|token|passwd|password|authorization|api[_-]?key|'
                         r'sk-[a-z0-9_-]{8,}|gh[pousr]_|[a-zA-Z0-9]{28,}',value)):
        return ''
    return f'{value}_/{reply[2]}/' if reply else value


def timestamp(v):
    if not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)',v):
        raise ValueError()
    datetime.fromisoformat(v.replace('Z','+00:00'))
    return v


def day(v):
    return datetime.strptime(v,'%Y-%m-%d').date().isoformat()


def fields(row, keys):
    return {k:clean(row[k]) for k in keys.split()}


def project(d):
    target = dict(mirror=True, today=day(d['today']), generated=d['generated'],
                  clock=timestamp(d['clock']), reviews=[], sources=[], leads=[],
                  needs=[], products=[], changes=[], ideas=[], weekly=[], cases=[],
                  validation=None)
    for r in d['reviews']:
        row = dict(fields(r,'decision coverage'), date=day(r['date']), items=[])
        for i in r['items']:
            row['items'].append(dict(fields(i,'topic verdict problem alternative payment next'),
                                     links=[[clean(k),link(url)] for k,url in i['links']]))
        target['reviews'].append(row)
    for r in d['sources']:
        ok = r['ok'] == 1
        target['sources'].append(dict(source=clean(r['source']), started=timestamp(r['started']),
                                      ok=ok, detail=('已采集' if ok else '采集失败')))
    for r in d['leads']:
        target['leads'].append(dict(fields(r,'title excerpt source state'),
                                     published=timestamp(r['published']),url=link(r['url'])))
    for r in d['needs']:
        target['needs'].append(dict(fields(r,'source topic pay note'),date=day(r['date']),url=link(r['url'])))
    for r in d['products']:
        target['products'].append(dict(fields(r,'name group price feature complaint alternative recorded'),
                                       url=link(r['url']),review=link(r['review']),
                                       hasReview=bool(r['review'])))
    for r in d['changes']:
        target['changes'].append(dict(fields(r,'name field old new'),date=day(r['date']),url=link(r['url'])))
    for r in d['ideas']:
        target['ideas'].append(dict(fields(r,'name topic target test risk stop stage'),
                                    links=[link(x) for x in r['links']]))
    for date,body in d['weekly']:
        target['weekly'].append([clean(date),clean(body)])
    for r in d['cases']:
        target['cases'].append(dict(fields(r,'topic note question'),focus=r['focus'] is True,
                                    date=day(r['date']),url=link(r['url'])))
    val=d.get('validation')
    if val is not None:
        rows=[]
        for r in val['rows']:
            nums={k:r[k] for k in METRICS}
            if any(type(x) is not int or not 0<=x<2**53 for x in nums.values()):
                raise ValueError()
            rows.append(dict(nums,day=day(r['day']),channel=r['channel'] if r['channel'] in CHANNELS else 'other'))
        target['validation']=dict(synced=timestamp(val['synced']), rows=rows)
    return target


def render(d):
    payload=json.dumps(project(d),ensure_ascii=False,separators=(',',':'),allow_nan=False)
    payload=payload.replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    template=TEMPLATE.read_text(encoding='utf-8')
    script=template.split('<script>')[1].split('</script>')[0]
    signature=b64encode(sha256(script.encode()).digest()).decode()
    return template.replace('__SCRIPT_HASH__',signature).replace('__DATA__',payload).encode()
