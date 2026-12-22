"""Inspect the final bytes, without reusing the redactor or opening connections."""
from collections import Counter
from hashlib import sha256
from html import unescape
import json
import re
import unicodedata
from urllib.parse import unquote

MARK = b'<!-- yunqidoc-radar-candidate-v1 -->\n'
START = b'<script type="application/json" id="payload">'
# Reviewed template without any payload. Template changes require a fresh review.
SHELL = '5d97a5d1629bf9bee2ef5f54e17e7a8b5ca2983cd3304923dddbb322a15f97ff'
MASK = '〔内容已遮蔽〕'
RULES = {
    'credential': r'-----\s*BEGIN|(?:gh[pousr]_|sk[-_]|github_pat_|glpat-|akia|asia|aiza|xox[baprs]-|hf_|npm_|ya29\.)[\w-]{8,}'
                  r'|(?:authorization|passwd|password|secret|passphrase|bearer|cookie|credential|token|'
                  r'api[\s_-]*key|(?:access|private)[\s_-]*key|密钥|私钥|密码|口令|验证码|授权码|令牌)'
                  r'|(?:^|[^\w])(?:pwd|pass|authz?|key|session(?:[._-]?id)?|sign(?:ature)?|client[_-]?id|'
                  r'otp|username|login|psk|sid|pin|账号|账户)\b[\s"\x27]*[:=]'
                  r'|[a-z0-9_-]{6,}\.[a-z0-9_-]{12,}\.[a-z0-9_-]{8,}|[a-z0-9_+=/-]{28,}'
                  r'|(?:ssh-rsa|ssh-ed25519)|\.(?:pem|ppk|pfx|p12|kdbx)\b',
    'contact': r'@|mailto:|\b(?:tel|sms):|\[\s*at\s*\]|\(\s*at\s*\)|\{\s*at\s*\}'
               r'|\bat\s+[\w.-]{1,64}\s*(?:\bdot\b|\[dot\]|\(dot\)|\.[a-z]{2,12}\b)'
               r'|\d{7,}|(?:\d[ .()+-]{0,3}){10}|微信|联系方式|电话|手机号|邮箱'
               r'|(?:^|\W)(?:u|user|wa\.me|t\.me|discord\.gg|github\.com)/'
               r'|(?:^|\W)(?:qq|discord|telegram|wechat|whatsapp|phone|skype|contact|mobile)\s*(?:id|number)?\s*[:=#]\s*\w',
    'address': r'(?:\d{1,3}\s*(?:\.|\[\.\]|\[dot\]|\(dot\))\s*){3}\d{1,3}'
               r'|(?:[\da-f]{1,4}:){3,}|::[a-f\d]|[a-f\d]::|localhost|\.local(?:domain)?\b',
    'path': r'\\|file:/|(?:^|\W)(?:[a-z]:/|\.\.?/|~[\w.-]*/|\$home/|%userprofile%/)'
            r'|/(?:home|root|users|tmp|mnt|srv|etc|usr|var|volumes|app|private|data|opt|run|'
            r'library|desktop|documents|downloads|storage|workspace|temp|windows|system|dev|proc|appdata)/'
            r'|(?<!\w)/(?:[\w.-]+/)+[\w.-]+|(?:^|[\s\x60"\x27])[\w.-]+/[\w.-]+/[\w.-]+'
            r'|\.ssh\b|\.aws\b|\.codex\b|known_hosts|authorized_keys|id_ed25519|id_rsa',
    'unexpected_link': r'://|www\.',
}
PATTERNS = {name:re.compile(pattern,re.I) for name,pattern in RULES.items()}
URL = re.compile(r'https://(?:github\.com/[A-Za-z0-9_-]+/[\w.-]+(?:/(?:issues|pull)/[0-9]{1,12})?/?'
                 r'|news\.ycombinator\.com/item\?id=[0-9]{1,12}'
                 r'|www\.reddit\.com/r/[A-Za-z0-9_]+/comments/[a-z0-9]{4,12}(?:/_/[a-z0-9]{4,12})?/?)',re.ASCII)
# Independently pinned inventory. Do not admit a new product destination by editing one rule.
PRODUCTS = 'd1238a7ae39598e1457d9f0fa07b92921199699dab3d64c7f6e0f95d8868773d'
LINK_FIELDS = {'leads.url','needs.url','products.url','products.review','cases.url',
               'changes.url','ideas.links','reviews.items.links'}
TIMES = {'generated','clock','leads.published','sources.started','validation.synced'}
FIELDS = {
    '':'mirror today generated clock reviews sources leads needs products changes ideas weekly cases validation',
    'reviews':'decision coverage date items', 'reviews.items':'topic verdict problem alternative payment next links',
    'sources':'source started ok detail', 'leads':'title excerpt source state published url',
    'needs':'source topic pay note date url', 'products':'name group price feature complaint alternative recorded url review hasReview',
    'changes':'name field old new date url', 'ideas':'name topic target test risk stop stage links',
    'cases':'topic note question focus date url', 'validation':'synced rows',
    'validation.rows':'day channel visits started finished pricing signups testers yes_19 maybe no feedback'
}


def decode(s):
    for _ in range(4):
        before = s
        s = unicodedata.normalize('NFKC',unescape(unquote(s)))
        s = re.sub(r'\\(?:u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2}))',
                   lambda m: chr(int(m[1] or m[2],16)),s)
        if before == s:
            break
    return ''.join(c for c in s if unicodedata.category(c) not in ('Cf','Cc'))


def unique(pairs):
    obj = dict(pairs)
    if len(obj)!=len(pairs):
        raise ValueError()
    return obj


def scan(page, profile):
    hits=Counter()
    masks=Counter()
    report={'bytes':len(page),'sha256':sha256(page).hexdigest(),'strings':0,'links':0,
            'masked_fields':0,'masked_leads':0,'mask_counts':masks,'hits':hits}

    def check(s, path):
        if path != 'url_component':
            report['strings']+=1
        if s == MASK:
            masks[path]+=1
            report['masked_fields']+=1
            return
        if path == 'validation.rows.channel':
            if s not in 'direct reddit discord github forum x friend youtube unknown other'.split():
                hits['unexpected_channel']+=1
        elif path.startswith('validation.rows.') and path!='validation.rows.day':
            hits['unexpected_metric']+=1
        if path in TIMES:
            if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2}))?',s):
                hits['timestamp']+=1
            return
        if path in LINK_FIELDS and s.startswith('https://'):
            report['links']+=1
            if s in approved_products:
                return
            if not URL.fullmatch(s) or '..' in s or '/./' in s:
                hits['unapproved_url']+=1
                return
            if 'news.ycombinator.com/' in s:
                return
            for segment in s.split('/')[3:]:
                if segment:
                    check(segment,'url_component')
            return
        if path in LINK_FIELDS-{'reviews.items.links'} and s:
            hits['unapproved_url']+=1
        normalized=decode(s)
        for key,pattern in PATTERNS.items():
            if pattern.search(normalized) or (s!=normalized and pattern.search(s)):
                hits[key]+=1

    def walk(v,path=''):
        if type(v)==dict:
            if path not in FIELDS or set(v)!=set(FIELDS[path].split()):
                hits['schema']+=1
                return
            for k,x in v.items():
                if path=='reviews.items' and k=='links':
                    for label,url in x:
                        check(label,'review_label')
                        check(url,'leads.url')
                else:
                    walk(x,path+'.'+k if path else k)
        elif type(v)==list:
            for x in v:
                walk(x,path)
        elif type(v)==str:
            check(v,path)
        elif type(v) not in (bool,int,type(None)):
            hits['schema']+=1

    try:
        if not page.startswith(MARK) or not page.rstrip().endswith(b'</html>'):
            raise ValueError()
        if profile=='dashboard':
            from dashboard import PRODUCT_URLS
            approved_products=PRODUCT_URLS
            if sha256('\n'.join(sorted(approved_products)).encode()).hexdigest()!=PRODUCTS:
                hits['link_inventory']+=1
            shell,sep,rest=page[len(MARK):].partition(START)
            data,close,tail=rest.partition(b'</script>')
            if not sep or not close or sha256(shell+sep+close+tail).hexdigest()!=SHELL:
                hits['template']+=1
            if b'<' in data or b'>' in data or b'&' in data:
                hits['unsafe_embedding']+=1
            obj=json.loads(data,object_pairs_hook=unique)
            if not isinstance(obj,dict) or obj.get('mirror') is not True:
                raise ValueError()
            walk(obj)
            report['masked_leads']=sum(MASK in row.values() for row in obj['leads'])
            report['leads']=len(obj['leads'])
        elif profile in ('counts','brief'):
            body=page.decode().split('<body>')[1].split('</body>')[0]
            if re.search(r'<(?!/?(?:section|small|h1|time|main|div|b|p|article|header|strong|span|h2|details|summary)>)',body):
                hits['unexpected_markup']+=1
            for s in re.split('<[^>]+>',body):
                if s and not re.fullmatch(r'北京时间 \d{4}-\d\d-\d\d \d\d:\d\d 生成',s):
                    check(s,'brief')
        else:
            raise ValueError()
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,RecursionError):
        hits['invalid_page']+=1
    report['passed']=not hits
    return report
