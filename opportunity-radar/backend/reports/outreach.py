"""Local ReelPreflight discussion queue. No account lookup, network or messaging."""
from datetime import date, datetime, timedelta, timezone
import re
from urllib.parse import urlsplit

BJ = timezone(timedelta(hours=8))
DAYS = 30
# A priority is about research fit, never purchasing intent.
TOPICS = {
    '废片与版本': ('文件齐全也可能没有可交付的版本。', '问清弃用原因记在哪里，以及重新选片时如何避免误用。',
        'When you last had several takes of a shot, how did you mark the ones you ruled out so you wouldn’t pick them again later?'),
    '漏片核对': ('输出缺失与镜头清单核对直接相关。', '问对方如何确认缺片、定位提示词，以及上次花了多久。',
        'The last time an output was missing, how did you work out which prompt to run again?'),
    '命名核对': ('自动后缀可能影响提示词与成片的对应。', '先确认现有命名规则能否直接解决核对问题。',
        'How did you match the files back to the shot list after the last batch added its own suffixes?'),
    '批量生成': ('批量排队后可能有逐项验收的需求。', '先问队列结束后的核对过程，别预设对方漏了片。',
        'After your last batch finished, how did you check which prompts produced a usable video?'),
    '中断恢复': ('中断后的补跑可能造成重复生成。', '确认队列历史能否定位未完成的任务。',
        'After the interruption, what helped you tell which jobs had already saved a usable clip?'),
    '预览验收': ('试片通过与最终交付是两个不同步骤。', '问如何追踪通过预览但还没完成放大的镜头。',
        'How did you keep track of which previews were approved but still needed a final render?'),
    '尺寸预检': ('错误尺寸可能影响整批任务。', '问清错误在入队前还是渲染后被发现。',
        'On your last run, when did you notice the size mismatch, and what did you have to redo?'),
    '替代方案': ('现有工具可能已解决问题。', '弄清脚本或插件已经覆盖的步骤，记录反证。',
        'Which parts of checking a batch does your current setup already handle well?'),
}
RULES = [
    ('废片与版本',r'废片|弃用|全被拒|没有可用版本|rejected takes|unusable (?:clips|takes)|mark.*(?:bad|rejected) takes'),
    ('预览验收',r'试片|先验收|预览.*放大|preview.{0,45}upscal'),
    ('漏片核对',r'漏片|缺片|丢片|未保存|没有保存|漏掉.*镜头|(?:missing|lost|no) (?:output|clip|video|file)s?\b|(?:not|never|doesn.t|didn.t|fails? to) sav(?:e|ing)\b|overwrite.*(?:file|clip|video)'),
    ('命名核对',r'命名|后缀|镜头编号|文件前缀|file[ _-]?name|auto.?suffix|naming convention|match.{0,25}(?:prompts|shot list)'),
    ('中断恢复',r'补跑|中断恢复|重跑|resume.{0,20}queue|(?:queue|batch|overnight).{0,40}(?:crash|interrupt|fail|recover)|restart.{0,20}batch'),
    ('批量生成',r'批量排队|批量生成|批量出片|多条提示词|multiple prompts|batch(?: of)? (?:video|clip|prompt|render|generat)|queue.{0,30}(?:videos|prompts)'),
    ('尺寸预检',r'尺寸预检|wrong resolution|invalid dimensions'),
]
CONTEXT = re.compile(r'comfyui|wan2[._]2|videohelpersuite|batch.{0,25}(?:video|clip)|(?:video|clip).{0,30}batch|shot list|镜头|提示词|出片|视频生成',re.I)
REQUEST = re.compile(r'how (?:do|can|would)|any(?:one| way| tool)|looking for|need (?:help|a tool)|求助|怎么|如何|希望|寻找',re.I)
PROMO = re.compile(r'\bshow hn\b|i (?:built|made|launched)|check out my|launching my|发布自己的|自荐',re.I)


def identify(url):
    """Only stable public discussion URLs. Strip trackers; keep Reddit comment identity."""
    if not isinstance(url,str) or re.search(r'[\s\\<>]',url):
        return None
    try:
        p=urlsplit(url)
    except ValueError:
        return None
    if p.scheme!='https':
        return None
    host=p.netloc.lower()
    path=p.path.rstrip('/')
    if host in ('www.reddit.com','reddit.com','old.reddit.com'):
        m=re.fullmatch(r'/r/([a-z0-9_]+)/comments/([a-z0-9]+)(?:/([\w-]+))?(?:/([a-z0-9]+))?',path,re.I)
        if m:
            sub,post,slug,comment=m.groups()
            if slug=='comment' and not comment:
                return None
            suffix='/comment/'+comment if comment else ''
            return ('Reddit', 'r/'+sub, 'https://www.reddit.com/r/'+sub+'/comments/'+post+suffix+'/')
    if host=='github.com' and re.fullmatch(r'/[\w.-]+/[\w.-]+/issues/\d+',path) and '/..' not in path:
        return ('GitHub', 'GitHub · '+path.split('/')[2], 'https://github.com'+path)
    if host=='news.ycombinator.com' and path=='/item':
        m=re.fullmatch(r'id=(\d+)(?:&.*)?',p.query)
        if m:
            return ('Hacker News','Hacker News','https://news.ycombinator.com/item?id='+m[1])
    return None


def day(value):
    if not isinstance(value,str):
        return None
    try:
        if len(value)==10:
            return date.fromisoformat(value)
        return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(BJ).date()
    except (ValueError, OverflowError):
        return None


def queue(data):
    today=day(data['today'])
    grouped={}
    for source in ('leads','needs','cases'):
        for item in data.get(source,[]):
            identity=identify(item.get('url'))
            if identity:
                grouped.setdefault(identity,{})[source]=item
    results=[]
    for (channel,community,url),items in grouped.items():
        case,need,raw=(items.get(k,{}) for k in ('cases','needs','leads'))
        record=case or need or raw
        published=day(record.get('date') or record.get('published'))
        if not published or not 0 <= (today-published).days < DAYS:
            continue
        age=(today-published).days
        if raw.get('state')=='closed':
            continue
        curated=bool(case or need)
        # A story headline alone is not evidence that an HN commenter needs help.
        text=(case.get('note') or need.get('note') or
              (('' if channel=='Hacker News' else raw.get('title',''))+' '+raw.get('excerpt','')))
        if not case and (not CONTEXT.search(text+' '+url) or PROMO.search(text)):
            continue
        topic=next((name for name,pattern in RULES if re.search(pattern,text,re.I)),case.get('topic'))
        if topic not in TOPICS:
            continue
        why,angle,question=TOPICS[topic]
        if isinstance(case.get('question'),str) and case['question']:
            question=case['question']
        # Never interpolate raw posts, contact information or handles into a draft.
        note=case.get('note') or need.get('note')
        if not note:
            ref = 'Issue #'+url.split('/')[-1] if channel=='GitHub' else 'HN 评论'
            note=ref+' 提及'+('队列异常' if topic=='中断恢复' else topic)+'。打开原文确认是否影响交付。'
        if re.search(r'@|https?://|(?:\d[ -]?){10,}|[/\\](?:users|home|root)[/\\]',note,re.I):
            note='摘要可能含联系方式或路径，请核对原文。'
        if not re.fullmatch(r"[A-Za-z][^@<>\n]{5,330}\?",question) or re.search(r'://|www\.|(?:\d[ -]?){10,}|[/\\](?:users|home|root)[/\\]',question,re.I):
            question=TOPICS[topic][2]
        fresh=age<7
        priority='高' if fresh and curated and (topic in ('废片与版本','漏片核对','中断恢复','命名核对') or case.get('focus') or REQUEST.search(text)) else '中'
        if not fresh or not curated or topic in ('预览验收','尺寸预检','替代方案'):
            priority='中' if fresh else '低'
        if channel=='GitHub' or not fresh:
            action='仅研究'
            advice='仅记录技术问题，不在 Issue 里推广。' if channel=='GitHub' else '已有一周以上，留作访谈素材，不挖旧帖。'
        elif not curated:
            action='待核实'
            advice='仅命中关键词。先确认是否在求助、是否已有解决方案。'
        elif topic in ('命名核对','漏片核对','批量生成','中断恢复'):
            action='可交流'
            advice='先解决原问题。仅在对方主动询问工具且版规允许时，说明你是开发者并介绍演示。'
        else:
            action='先调研'
            advice='先了解现有做法，不主动推荐产品。'
        recorded=day(need.get('recorded') or raw.get('discovered'))
        if day(case.get('recorded')):
            recorded=day(case['recorded'])
        if recorded and not published <= recorded <= today:
            recorded=None
        results.append(dict(url=url,channel=channel,community=community,date=str(published),
                            recorded=str(recorded) if recorded else None,
                            topic=topic,priority=priority,note=note,reason=why,angle=angle,
                            action=action,advice=advice,curated=curated,question=question))
    results.sort(key=lambda x:('高中低'.index(x['priority']),not x['curated'],
                               -day(x['date']).toordinal(),x['url']))
    return results
