"""Sample 90 local calendar days. Keep the original API references in SQLite."""
import json
from urllib.parse import urlencode
import time
import re
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from backend import common as radar, database
from backend.collectors.sources import fetch,plain

GROUPS=[
 'repo:Comfy-Org/ComfyUI repo:Comfy-Org/ComfyUI_frontend repo:Kosinkadink/ComfyUI-VideoHelperSuite video in:title,body',
 'repo:Kijai/ComfyUI-WanVideoWrapper repo:Lightricks/ComfyUI-LTXVideo repo:Lightricks/LTX-2 repo:Lightricks/LTX-Video repo:Wan-Video/Wan2.2',
 'repo:SubtitleEdit/subtitleedit repo:m-bain/whisperX repo:openai/whisper repo:Softcatala/whisper-ctranslate2 repo:jianchang512/pyvideotrans',
 'repo:mifi/lossless-cut repo:openshot/openshot-qt repo:remotion-dev/remotion repo:OpenCut-app/OpenCut video in:title,body',
 'repo:Comfy-Org/ComfyUI_frontend repo:Comfy-Org/ComfyUI queue in:title',
 'repo:Facefusion/facefusion repo:Comfy-Org/ComfyUI repo:Comfy-Org/ComfyUI_frontend assets in:title'
]
def clean(text):
    text=re.split(r"```|### (?:Logs|System Information|Stack Trace|Workflow)|Traceback \(",text or "",flags=re.I)[0]
    return plain(re.sub(r"(?i)\b[A-Z]:\\\S+|/(?:home|Users)/\S+|https?://\S+|\S+@\S+", "", text))

def github(start,end):
    for i,group in enumerate(GROUPS):
        for n in range(1,6):
            params=dict(q=f'is:issue {group} created:{start.date()}..{end.date()}',sort='created',order='desc',per_page=100,page=n)
            rows=[]
            try:
                result=fetch("https://api.github.com/search/issues?"+urlencode(params))
                for x in result['items']:
                    if 'pull_request' in x or (x.get('user') or {}).get('type')=='Bot':continue
                    rows.append((x['html_url'],x['created_at'],x['title'],clean(x['body']),x['state'],(x.get('user') or {}).get('login')))
                save('GitHub',rows,start,end)
                print(i,n,len(rows),result['total_count'],flush=True)
                done=n*100>=result['total_count']
            except Exception as exc:
                print(i,n,str(exc),flush=True);done=True
            time.sleep(6.4)
            if done:break

def hn(start,end):
    for query in ['AI video','ComfyUI','video generation','text to video','AI filmmaker','Kling','Seedance','video editing','video transcription']:
        try:
            params=dict(query=query,tags="comment",numericFilters=f"created_at_i>{int(start.timestamp())},created_at_i<{int(end.timestamp())}",hitsPerPage=700)
            data=fetch("https://hn.algolia.com/api/v1/search_by_date?"+urlencode(params))
            rows=[]
            for x in data['hits']:
                t=plain(x.get('comment_text'))
                if re.search(r"\b(ai.video|video generat|generat.{0,16}video|comfyui|kling\b|seedance|veo [23]|text.to.video|image.to.video|ai.film|video edit|video transcri)",t,re.I):
                    rows.append(("https://news.ycombinator.com/item?id="+str(x['objectID']),x["created_at"],x.get("story_title") or t[:90],t,"",x.get('author')))
            save('Hacker News',rows,start,end)
            print(query,len(rows),flush=True)
        except Exception as exc:print(query,str(exc),flush=True)

def save(src,rows,start,end):
    with database.session() as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS authors(url TEXT PRIMARY KEY, code TEXT)")
            for url,dt,title,body,state,author in rows:
                when=datetime.fromisoformat(dt.replace('Z','+00:00'))
                if not start<=when<=end: continue
                db.execute('INSERT OR IGNORE INTO leads VALUES (?,?,?,?,?,?,?,?)',(radar.check_url(url),src,radar.stamp(when),title[:300],body[:900],state,radar.stamp(end),radar.stamp(end)))
                if author:
                    code=hashlib.sha256((src+author).encode()).hexdigest()[:12]
                    db.execute('INSERT OR REPLACE INTO authors VALUES (?,?)',(url,code))

if __name__=='__main__':
    end=datetime.now(radar.UTC)
    start=(end.astimezone(radar.TZ)-timedelta(days=89)).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(radar.UTC)
    with radar.run_lock():
        database.initialize()
        with ThreadPoolExecutor(2) as pool:
            jobs=[pool.submit(fn,start,end) for fn in (github,hn)]
            for job in jobs:job.result()
