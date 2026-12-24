"""All targets are synthetic. Nothing is posted or accessed remotely."""
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from io import StringIO

from backend import handoff, watches
from backend.common import TZ, write
from backend.web import api

BASE = 'https://www.reddit.com/r/demo/comments/post1/comment/'


class HandoffTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        now = datetime.now(TZ)
        self.row = dict(topic='测试', target=BASE+'parent/', context='测试核对流程',
                        draft='What did you use last time?', checked_at=now.isoformat())
        self.registration = dict(topic='测试', target=self.row["target"],
                                 url=BASE+'mine/', day=now.date().isoformat())

    def prepare(self, row):
        write(self.root / handoff.FILE, json.dumps([row]))

    def test_normalize_before_saving_and_keep_previous_on_error(self):
        post = BASE.split('comment/')[0]
        row = dict(self.row, target=post+'topic/?extra=discard')
        self.assertEqual(handoff.prepare(self.root, [row]), 1)
        self.assertNotIn('discard', (self.root / handoff.FILE).read_text())
        with self.assertRaises(ValueError):
            handoff.prepare(self.root, [row, self.row])
        self.assertEqual(handoff.feed(self.root)['picks'][0]['target'], post)
        self.assertEqual(handoff.prepare(self.root, []), 0)
        self.assertFalse(handoff.feed(self.root)['picks'])

    def test_domain_follows_verified_target(self):
        handoff.prepare(self.root, [dict(self.row, domain="音频与语音")])
        self.assertEqual(handoff.feed(self.root)["picks"][0]["domain"], "音频与语音")
        handoff.register(self.root, self.registration)
        self.assertEqual(watches.inbox(self.root)["threads"][0]["domain"], "音频与语音")
        with self.assertRaises(ValueError):
            handoff.prepare(self.root, [dict(self.row, domain="invalid")])

    def test_prepared_to_published_to_continuation(self):
        self.prepare(self.row)
        self.assertEqual(handoff.feed(self.root)['picks'][0]['target'], BASE+'parent/')
        first = handoff.register(self.root, self.registration)
        self.assertEqual(handoff.register(self.root, self.registration), first)
        status, data = api.get(self.root,'/api/outreach')
        self.assertEqual(status, 200)
        self.assertNotIn('mine/', json.dumps(data))
        self.assertFalse(data['picks'])
        self.assertEqual(data['tracked'][0]['target'], self.row['target'])
        incoming = BASE+'next/'
        watches.record(self.root, first, dict(status='ok', replies=[dict(url=incoming, kind='direct')]))
        self.assertTrue(handoff.feed(self.root)['tracked'][0]['answered'])
        self.assertEqual(first, handoff.register(self.root, dict(self.registration,
                         url=BASE+'more/', target=incoming)))
        thread, = watches.inbox(self.root)['threads']
        self.assertEqual(len(thread['mine']), 1)
        self.assertTrue(thread['replies'][0]['unread'])

    def test_no_stale_or_unverified_target(self):
        stale = datetime.now(TZ) - timedelta(hours=25)
        self.prepare(dict(self.row, checked_at=stale.isoformat()))
        self.assertFalse(handoff.feed(self.root)['picks'])
        for fields in (dict(target='https://www.reddit.com/r/demo/s/share'),
                       dict(url=BASE.replace('post1','post2')+'mine/'),dict(target=BASE+'mine/')):
            with self.assertRaises(ValueError):
                handoff.register(self.root,dict(self.registration,**fields))
        self.assertFalse(watches.inbox(self.root)['threads'])
        self.prepare(dict(self.row, draft='visit https://example.invalid'))
        self.assertEqual(api.get(self.root, '/api/outreach')[0], 503)
        self.assertEqual(api.get(self.root, '/api/outreach?file=other')[0], 404)

    def test_own_post_hides_same_post_picks_and_keeps_later_comments_together(self):
        post = BASE.removesuffix("comment/")
        handoff.prepare(self.root, [self.row])
        today = self.registration["day"]
        thread, = watches.change(self.root, dict(action="add_post", url=post+"my_title/",
            topic="我的主帖", domain="视频与剪辑", day=today, until=today))["threads"]
        result = handoff.feed(self.root)
        self.assertEqual(result["picks"], [])
        tracked, = result["tracked"]
        self.assertEqual(tracked["kind"], "post")
        self.assertEqual(tracked["post"], post)
        self.assertNotIn("我的主帖", json.dumps(result, ensure_ascii=False))
        self.assertEqual(handoff.register(self.root, self.registration), thread["id"])
        self.assertEqual(handoff.register(self.root, self.registration), thread["id"])
        record, = watches.inbox(self.root)["threads"]
        self.assertEqual([x["url"] for x in record["mine"]], [self.registration["url"]])
        self.assertFalse(handoff.feed(self.root)["tracked"][0]["answered"])
        watches.record(self.root, thread["id"], dict(status="ok", replies=[dict(url=BASE+"new/", kind="direct")]))
        self.assertTrue(handoff.feed(self.root)["tracked"][0]["answered"])

    def test_cli_warns_when_a_confirmed_comment_remains_outside_daily_checks(self):
        post = BASE.removesuffix("comment/")
        today = self.registration["day"]
        thread, = watches.change(self.root, dict(action="add_post", url=post, topic="主题",
            day=today, until=today, domain="视频与剪辑"))["threads"]
        watches.change(self.root, dict(action="pause", id=thread["id"], paused=True))
        output = StringIO()
        with patch.object(handoff, "ROOT", self.root), patch("sys.argv", ["handoff", "register"]), \
                patch("sys.stdin", StringIO(json.dumps(self.registration))), patch("sys.stdout", output):
            handoff.main()
        result, = watches.inbox(self.root)["threads"]
        self.assertTrue(result["paused"])
        self.assertEqual(len(result["mine"]), 1)
        self.assertIn("未纳入每日核查", output.getvalue())
