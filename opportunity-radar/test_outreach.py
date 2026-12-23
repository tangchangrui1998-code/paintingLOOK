from datetime import datetime
from pathlib import Path
import json
import tempfile
import unittest

import outreach
import radar

POST='https://www.reddit.com/r/comfyui/comments/abc123/matching_shots/'
ISSUE='https://github.com/Comfy-Org/ComfyUI/issues/123'


def case(url=POST, **changes):
    row=dict(url=url,date='2026-12-20',topic='批量生成',note='20 条提示词批量出片',
             question='How did you check your last batch?',focus=True)
    return dict(row,**changes)


def lead(url=ISSUE, **changes):
    row=dict(url=url,published='2026-12-19T16:12:00+00:00',discovered='2026-12-21T16:05:00+00:00',
             title='ComfyUI video queue crash',excerpt='How can I resume the queue?',state='open')
    return dict(row,**changes)


def rows(**parts):
    return outreach.queue(dict(today='2026-12-22',**parts))


class QueueTest(unittest.TestCase):
    def test_merge_and_thread_identity(self):
        need=case(POST+'?utm_source=abc',recorded='2026-12-22',note='other')
        reply=POST+'z123/'
        data=rows(needs=[need],cases=[case(),case(reply),case(POST.split('matching')[0]+'comment/z123/')])
        self.assertEqual(len(data),2)
        entry=next(x for x in data if x['recorded'])
        self.assertEqual(entry['note'],case()['note'])
        self.assertEqual(entry['action'],'可交流')
        self.assertEqual(entry['recorded'],'2026-12-22')
        self.assertEqual(entry['priority'],'高')
        self.assertNotIn('?',entry['url'])

    def test_admission_and_clock(self):
        for dt in ('2026-11-22','2026-12-23','not-a-date'):
            self.assertFalse(rows(cases=[case(date=dt)]))
        past=rows(cases=[case(date='2026-12-15')])[0]
        self.assertEqual((past['action'],past['priority']),('仅研究','低'))
        new=rows(leads=[lead()])[0]
        self.assertEqual((new['recorded'],new['date']),('2026-12-22','2026-12-20'))
        self.assertEqual(new['action'],'仅研究')
        self.assertFalse(new['curated'])
        self.assertFalse(rows(leads=[lead(state='closed')]))

    def test_noise_and_hn(self):
        hn='https://news.ycombinator.com/item?id=123'
        for text in ('This is cool', 'I built a ComfyUI tool for missing clips','Subtitle filename wrong'):
            self.assertFalse(rows(leads=[lead(hn,excerpt=text)]))
        entry=rows(leads=[lead(hn,excerpt='ComfyUI video batch: how do I find missing clips?')])[0]
        self.assertEqual((entry['channel'],entry['action']),('Hacker News','待核实'))
        self.assertFalse(rows(leads=[lead('https://www.producthunt.com/posts/sample')]))

    def test_rejected_versions(self):
        row=rows(cases=[case(note='镜头另记弃用原因',topic='命名核对',focus=False)])[0]
        self.assertEqual((row['topic'],row['action']),('废片与版本','先调研'))

    def test_unsafe_sources_and_data(self):
        for url in ('javascript:void(0)','http://github.com/u/r/issues/1',
                    'https://evil.invalid/r/test/comments/123/','https://me@github.com/u/r/issues/1'):
            self.assertFalse(rows(cases=[case(url)]))
        x=rows(cases=[case(note='someone@example.invalid',question='Read https://example.invalid now?')])[0]
        self.assertNotIn('example.invalid',json.dumps(x))
        x=rows(leads=[lead(excerpt='ComfyUI missing files someone@example.invalid')])[0]
        self.assertNotIn('example.invalid',json.dumps(x))

    def test_local_only(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ['market.js','validation.js','outreach.js','outreach.css','scout.js','scout.css','dashboard.html.in']:
                (root/name).write_bytes((radar.ROOT/name).read_bytes())
            radar.write(root/'reviews/2026-12-22.json',json.dumps(dict(decision='ok',coverage='check',items=[])))
            radar.write(root/'intel/reelpreflight.json',json.dumps([case()]))
            db=radar.connect(':memory:')
            self.addCleanup(db.close)
            radar.render(db,datetime(2026,12,22,9,tzinfo=radar.UTC),root,finalize=True)
            page=(root/'reports/index.html').read_text()
            mirror=(root/'reports/aliyun/index.html').read_text()
            for token in ('id="outreach"','function outreach()', '"outreach":', 'radar.reelpreflight.outreach.v1',
                          'function setupRadar()', '"discovery":', 'radar.v1.experiments'):
                self.assertIn(token,page)
                self.assertNotIn(token,mirror)
            for body in (page,mirror):
                self.assertNotIn('__OUTREACH_',body)
                self.assertNotIn('__SCOUT_',body)
