import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import radar
from backend.collectors import scout


NOW = datetime(2026,12,21,16,30,tzinfo=timezone.utc)
DAY = NOW.astimezone(scout.BJ).date()


def repo(i, name, stars=600):
    return dict(full_name='example/'+name, id=i, stargazers_count=stars,
                forks_count=11, created_at='2026-12-04T09:00:00Z')


def issue(number, uid, title='batch export', **kwargs):
    return dict(dict(number=number, title=title, state='open',
                     user=dict(id=uid, type='User', login='tester'),
                     created_at='2026-12-21T15:00:00Z'), **kwargs)


class Discovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pools = {'stars':[repo(1,'one')], 'forks':[repo(2,'two',45)]}

    def get(self, url):
        if '/search/' in url:
            pool = self.pools['stars' if 'sort=stars' in url else 'forks']
            return dict(items=pool)
        return [issue(1,1)]

    def run_capture(self, now=NOW, get=None):
        return scout.capture(self.root, now, radar.write, get or self.get)

    def load(self, day=DAY):
        return scout.load(self.root,day,radar.check_url)['repos']

    def test_topics_separate_author_roles_and_hide_sensitive_strings(self):
        entries = [issue(1,1),issue(1,3),issue(2,1),issue(3,2),
                   issue(4,1,pull_request={}), issue(5,3,pull_request={}),
                   issue(6,2,state='closed'), issue(7,3,state='closed',pull_request={}),
                   issue(8,4,user=dict(type='Bot',id=4)),
                   issue(9,4,user=dict(type='User',id=4,login='demo[bot]')),
                   issue(10,4,created_at='2026-09-10T00:00:00Z'),
                   issue(11,5,'batch tester@example.invalid'),
                   issue(12,6,'slow',pull_request={})]
        result = scout.sample(entries,NOW)
        self.assertEqual([result[k] for k in ('issues','prs','closed')],[4,3,1])
        first,second = result['topics']
        self.assertEqual((first['accounts'],first['askers'],first['builders']),(3,2,2))
        self.assertEqual(second['askers'],0)
        self.assertNotIn('tester',json.dumps(result))

    def test_chinese_description_follows_id_without_changing_snapshots(self):
        self.pools['stars'][0]['description'] = 'Model editor'
        self.run_capture()
        self.assertEqual(self.load()[0]['introZh'], '')
        radar.write(self.root/'intel/repo-zh.json', json.dumps({
            '1': {'name': 'example/one', 'summary': '编辑三维模型。'}}))
        self.pools['stars'][0]['full_name'] = 'example/renamed'
        self.pools['stars'].append(repo(3, 'one'))
        self.run_capture()
        renamed, replacement = self.load()[:2]
        self.assertEqual(renamed['introZh'], '编辑三维模型。')
        self.assertEqual(renamed['intro'], 'Model editor')
        self.assertEqual(replacement['introZh'], '')
        self.assertNotIn('introZh', scout.latest(self.root/'data/scout',DAY)['repos'][0])

    def test_exact_baseline_and_same_day_replace(self):
        self.run_capture(NOW-timedelta(days=14))
        self.pools['stars'][0].update(stargazers_count=650)
        self.run_capture(NOW-timedelta(days=7))
        self.pools['stars']=[repo(1,'renamed',700)]
        self.run_capture()
        self.pools['stars'][0].update(stargazers_count=730,forks_count=10)
        self.run_capture()
        r = self.load()[0]
        self.assertEqual(r['day'],str(DAY))
        self.assertIsNone(r['stars1'])
        self.assertEqual((r['stars7'],r['stars14'],r['accel'],r['forks7']),(80,130,30,-1))
        self.assertEqual(len(list((self.root/'data/scout').glob('20*.json'))),3)
        self.assertEqual(self.load(DAY-timedelta(days=7))[0]['name'],'example/one')

    def test_manual_scope_preserves_same_day_automatic_sample(self):
        def capture(domain, now=NOW):
            return scout.capture(self.root, now, radar.write, self.get, domain=domain)
        capture('视频与剪辑')
        self.pools['stars'] = [repo(3,'three')]
        self.assertEqual(capture('文档与数据')['sampled'], 2)
        self.assertCountEqual([r['id'] for r in self.load()], [1, 2, 3])
        self.pools['stars'] = [repo(4,'four')]
        capture('文档与数据')
        self.assertCountEqual([r['id'] for r in self.load()], [1, 2, 4])
        self.pools.pop('stars')
        capture('视频与剪辑', NOW+timedelta(days=1))
        self.assertCountEqual([r['id'] for r in self.load(DAY+timedelta(days=1))], [1, 2])

    def test_empty_success_clears_only_this_scope_and_failure_keeps_old_pool(self):
        def zero(url):
            return dict(items=[], total_count=0, incomplete_results=False)

        def capture(domain, fetch):
            return scout.capture(self.root, NOW, radar.write, fetch, domain=domain)

        video, docs = "视频与剪辑", "文档与数据"
        capture(video, self.get)
        self.pools = {'stars': [repo(3, 'three')], 'forks': [repo(4, 'four', 45)]}
        capture(docs, self.get)
        def partial(url):
            if 'sort=forks' in url:
                raise TimeoutError
            return zero(url)
        report = capture(video, partial)
        self.assertEqual((len(report['problems']), report['sampled']), (1, 0))
        self.assertCountEqual([r['id'] for r in self.load()], [2, 3, 4])
        report = capture(video, zero)
        self.assertEqual((report['problems'], report['sampled']), ([], 0))
        self.assertCountEqual([r['id'] for r in self.load()], [3, 4])
        self.assertEqual(scout.latest(self.root/'data/scout', DAY)['scope_ids'][video], [])
        self.assertEqual(len(capture(docs, lambda _: dict(items=[]))['problems']), 2)
        self.assertCountEqual([r['id'] for r in self.load()], [3, 4])
        statuses = scout.load(self.root, DAY, radar.check_url)['status']['by_domain']
        self.assertEqual(statuses[video], report)
        self.assertTrue(statuses[docs]['problems'])
        self.assertFalse(capture(docs, zero)['problems'])
        self.assertEqual(self.load(), [])

    def test_failure_preserves_dates_without_false_growth(self):
        self.run_capture(NOW-timedelta(days=2))
        old = self.pools.pop('stars')
        status = self.run_capture(NOW-timedelta(days=1))
        self.assertEqual(status['sampled'],1)
        self.assertEqual(len(status['problems']),1)
        self.assertEqual(self.load()[0]['day'],str(DAY-timedelta(days=2)))
        self.assertEqual(self.run_capture(get=lambda url: dict(items=[],incomplete_results=True))['sampled'],0)
        self.assertEqual(len(self.load()),2)
        self.pools['stars']=old
        def unavailable(url):
            if '/issues?' in url:
                raise TimeoutError()
            return self.get(url)
        status = self.run_capture(get=unavailable)
        self.assertEqual(len(status['problems']),2)
        self.assertEqual(status['checked'],0)
        self.assertIsNone(self.load()[0]['stars1'])
        self.assertEqual(self.load()[0]['sample']['day'],str(DAY-timedelta(days=2)))
        self.assertEqual(self.load()[1]['stars1'],0)

    def test_watchlist_rotation_and_bounds(self):
        self.pools = {k:[repo(i,str(i),n) for i in range(start,start+6)]
                      for k,start,n in [('stars',1,600),('forks',10,50)]}
        radar.write(self.root/'intel/watch.json','["example/6","example/15"]')
        self.assertEqual(self.run_capture(NOW-timedelta(days=1))['checked'],6)
        self.assertEqual(self.run_capture()['checked'],6)
        rows = self.load()
        self.assertEqual(sum('sample' in r for r in rows),10)
        self.assertEqual([r['id'] for r in rows if r.get('sample',{}).get('day')==str(DAY)],
                         [3,4,6,12,13,15])

    def test_untrusted_input(self):
        self.pools['stars'] += [repo(3,'..'),repo(4,'bad?'),dict(repo(5,'other'),private=True)]
        self.run_capture()
        self.assertEqual(len(self.load()),2)
        record = dict.fromkeys('name area title amount basis design path limits test'.split(),'sample')
        record['urls']=['javascript:void(0)']
        radar.write(self.root/'intel/income'/f'{DAY}.json',json.dumps([record]))
        with self.assertRaises(ValueError):
            self.load()
