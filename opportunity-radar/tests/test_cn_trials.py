"""Domestic trial attribution, snapshots and local-only evidence."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.message import Message
from io import BytesIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from backend import cn_outreach, cn_tracking, cn_trials, database, domestic, dsh, pipeline, store, xianyu
from backend.common import TZ
from backend.web import api


TRIAL = dict(action="create", idea="字幕返工", hypothesis="私人假说：提供字幕检查会带来付费",
             stop_rule="两周无付款即停止", goal="paid", target=2)
POST = dict(action="register", platform="知乎", kind="文章", title="字幕检查清单",
            url="https://zhuanlan.zhihu.com/p/123456")
LISTING = dict(action="register", title="字幕校对", url="https://www.goofish.com/item?id=812345678",
               price=19.9, offer="校对一分钟字幕")
CLOSE = dict(decision="调整方向", conclusion="私人结论：缩短交付时间")


class TrialTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "dashboard.html.in").write_text("<html><head></head>__DATA__</html>", encoding="utf8")
        database.initialize(self.root)
        self.pid = cn_outreach.change(self.root, POST)["id"]
        self.lid = xianyu.change(self.root, LISTING)["id"]

    def create(self, **fields):
        return cn_trials.change(self.root, dict(TRIAL, **fields))["selected"]

    def get(self, trial_id):
        return next(t for t in cn_trials.feed(self.root)["items"] if t["id"] == trial_id)

    def update(self, trial_id, action, **fields):
        command = dict(id=trial_id, action=action, version=self.get(trial_id)["version"])
        response = cn_trials.change(self.root, dict(command, **fields))
        self.assertEqual(response["selected"], trial_id)
        return next(t for t in response["items"] if t["id"] == trial_id)

    def listing(self):
        return next(l for l in cn_trials.feed(self.root)["listings"] if l["id"] == self.lid)

    def start(self, trial_id, history=False):
        return self.update(trial_id, "start", listing_id=self.lid, price_id=self.listing()["price_id"],
                           include_history=history)

    def manual(self, **fields):
        xianyu.change(self.root, dict(action="metrics", id=self.lid, **fields))

    def replies(self, *texts):
        check = dict(url=POST["url"], status="ok", checked_at=datetime.now(TZ).isoformat(),
                     replies=[dict(author="甲", text=text, draft="私人跟进草稿") for text in texts])
        cn_tracking.record(self.root, [cn_tracking.normalize_check(check)])

    def post(self, path, payload):
        data = json.dumps(payload).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(data))
        request = SimpleNamespace(path=path, headers=headers, rfile=BytesIO(data))
        return api.post(request, self.root)

    def test_api_and_version_conflicts(self):
        endpoint = "/api/cn-trials"
        self.assertEqual(api.get(self.root, endpoint + "?other=1")[0], 404)
        self.assertEqual(self.post(endpoint, dict(TRIAL, goal="unknown"))[0], 400)
        status, result = self.post(endpoint, TRIAL)
        self.assertEqual(status, 200)
        status, current = api.get(self.root, endpoint)
        self.assertEqual(status, 200)
        item = current["items"][0]
        self.assertEqual(item["id"], result["selected"])
        link = dict(action="link", id=item["id"], published_id=self.pid, version=item["version"])
        self.assertEqual(self.post(endpoint, link)[0], 200)
        self.assertEqual(self.post(endpoint, dict(link, action="unlink"))[0], 409)
        self.assertEqual(self.post("/api/cn-outreach", dict(action="delete", id=self.pid))[0], 409)

    def test_opportunity_and_review_revision_survive_evidence_updates(self):
        source = dict(platform="知乎", title="求助校对", url="https://www.zhihu.com/question/123456",
                      excerpt="如何排查错字？")
        records = domestic.loads(json.dumps([source]))
        self.assertEqual(pipeline.execute("ingest", self.root, records=records)["status"], "ok")
        with database.session(self.root) as db:
            observation = store.list_items(db, root=self.root)["items"][0]["id"]
        first = self.create(observation=observation, revision=1)
        with self.assertRaises(cn_trials.Conflict):
            self.create(observation=observation, revision=2)
        updated = domestic.loads(json.dumps([dict(source, excerpt="需要双语校对")]))
        pipeline.execute("ingest", self.root, records=updated)
        other = self.create(observation=observation, revision=2, goal="revenue", target=19.9)
        original, newer = self.get(first), self.get(other)
        self.assertEqual(original["idea_id"], newer["idea_id"])
        self.assertEqual((original["observation"], original["revision"]), (observation, 1))
        self.assertEqual(original["url"], source["url"])
        self.assertEqual(newer["revision"], 2)
        self.assertEqual(newer["target"], 19.9)

    def test_bad_input_does_not_leave_orphans(self):
        for fields in ({"goal": "unknown"}, {"target": 0}, {"target": True}, {"target": 0.5},
                       {"goal": "revenue", "target": 2.001}, {"idea": " "}, {"hypothesis": ""},
                       {"url": "http://example.org"}, {"observation": 1}, {"include_history": True}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.create(**fields)
        with database.session(self.root) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM cn_opportunities").fetchone()[0], 0)
        self.assertEqual(cn_trials.feed(self.root)["items"], [])

    def test_only_linked_posts_count_replies_and_unlink_releases_post(self):
        a, b = self.create(goal="replies"), self.create()
        self.replies("想试用")
        self.replies("想试用", "支持英文吗？")
        self.assertEqual(self.get(a)["totals"]["replies"], 0)
        linked = self.update(a, "link", published_id=self.pid)
        self.assertEqual(linked["totals"], {"posts": 1, "replies": 2})
        with self.assertRaises(cn_trials.Conflict):
            self.update(b, "link", published_id=self.pid)
        with self.assertRaises(cn_trials.Conflict):
            self.update(b, "unlink", published_id=self.pid)
        self.update(a, "unlink", published_id=self.pid)
        self.assertEqual(self.get(a)["totals"]["posts"], 0)
        self.assertEqual(self.update(b, "link", published_id=self.pid)["totals"]["replies"], 2)

    def test_round_delta_uses_per_field_baseline_and_late_public_checks(self):
        trial = self.create()
        self.manual(paid=2, revenue=39.8, chats=5)
        active = self.start(trial)["rounds"][0]
        start = datetime.fromisoformat(active["opened_at"])
        checks = [dict(url=LISTING["url"], checked_at=datetime.now(TZ).isoformat(), views=120, wants=9),
                  dict(url=LISTING["url"], checked_at=(start - timedelta(hours=1)).isoformat(),
                       views=100, wants=7)]
        xianyu.record_checks(self.root, xianyu.loads(json.dumps(checks)))
        self.manual(paid=3, revenue=59.7)
        expected = dict(paid=1, revenue=19.9, chats=0, views=20, wants=2)
        self.assertEqual(self.get(trial)["rounds"][0]["delta"], expected)
        ended = self.update(trial, "finish", round_id=active["id"])
        self.assertEqual(ended["rounds"][0]["delta"], expected)
        self.manual(paid=6)
        self.assertEqual(self.get(trial)["totals"]["paid"], 1)
        with self.assertRaises(cn_trials.Conflict):
            self.update(trial, "finish", round_id=active["id"])
        self.start(trial)
        self.manual(paid=7)
        self.assertEqual(self.get(trial)["totals"]["paid"], 2)

    def test_only_first_round_can_include_history_and_no_overlap(self):
        a, b = self.create(), self.create()
        self.manual(chats=4, paid=1)
        self.assertTrue(self.listing()["first_round"])
        first = self.start(a, history=True)
        self.assertEqual(first["totals"]["paid"], 1)
        self.assertFalse(self.listing()["first_round"])
        with self.assertRaises(cn_trials.Conflict):
            self.start(b)
        round_id = first["rounds"][0]["id"]
        with self.assertRaises(cn_trials.Conflict):
            self.update(b, "finish", round_id=round_id)
        self.update(a, "finish", round_id=round_id)
        with self.assertRaises(cn_trials.Conflict):
            self.start(b, history=True)
        self.assertEqual(self.start(b)["totals"]["paid"], 0)

    def test_price_and_offer_changes_finish_current_round_and_reject_stale_price(self):
        trial = self.create()
        previous = self.listing()["price_id"]
        xianyu.change(self.root, dict(LISTING, price=29.9))
        self.assertFalse(self.listing()["first_round"])
        with self.assertRaises(cn_trials.Conflict):
            self.start(trial, history=True)
        with self.assertRaises(cn_trials.Conflict):
            self.update(trial, "start", listing_id=self.lid, price_id=previous)
        current = self.start(trial)
        self.manual(paid=2, revenue=59.8)
        xianyu.change(self.root, dict(LISTING, price=29.9, title="修正标题"))
        self.assertIsNone(self.get(trial)["rounds"][0]["closed_at"])
        xianyu.change(self.root, dict(LISTING, price=39.9))
        closed = self.get(trial)
        self.assertGreater(closed["version"], current["version"])
        self.assertTrue(closed["rounds"][0]["closed_at"])
        self.assertEqual(closed["rounds"][0]["price"], 29.9)
        self.start(trial)
        self.manual(paid=3, revenue=99.7)
        xianyu.change(self.root, dict(LISTING, price=39.9, offer="校对两分钟字幕"))
        closed = self.get(trial)
        self.assertTrue(closed["rounds"][0]["closed_at"])
        self.assertEqual(closed["rounds"][0]["delta"]["revenue"], 39.9)
        self.assertEqual(closed["totals"]["revenue"], 99.7)

    def test_listing_removal_seals_round_without_losing_evidence(self):
        trial = self.create()
        self.start(trial)
        self.manual(chats=3)
        xianyu.change(self.root, dict(action="delete", id=self.lid))
        item = self.get(trial)["rounds"][0]
        self.assertTrue(item["closed_at"])
        self.assertEqual(item["delta"], {"chats": 3})
        self.assertEqual(item["url"], LISTING["url"])
        self.assertIsNone(item["listing_id"])

    def test_archived_trial_is_immutable_after_more_replies_sales_and_deletion(self):
        trial = self.create()
        self.update(trial, "link", published_id=self.pid)
        self.replies("报价多少？")
        self.start(trial)
        self.manual(paid=1)
        with self.assertRaises(cn_trials.Invalid):
            self.update(trial, "close", decision="继续投入", conclusion=" ")
        self.assertIsNone(self.get(trial)["rounds"][0]["closed_at"])
        frozen = self.update(trial, "close", **CLOSE)
        self.assertTrue(frozen["rounds"][0]["closed_at"])
        self.assertEqual(frozen["totals"], {"posts": 1, "replies": 1, "paid": 1})
        with self.assertRaises(cn_trials.Conflict):
            self.update(trial, "unlink", published_id=self.pid)
        self.manual(paid=5)
        self.replies("还有名额吗？")
        cn_outreach.change(self.root, dict(action="delete", id=self.pid))
        xianyu.change(self.root, dict(action="delete", id=self.lid))
        database.initialize(self.root)
        self.assertEqual(self.get(trial), frozen)

    def test_two_tabs_cannot_both_commit_against_one_version(self):
        trial = self.create()
        version = self.get(trial)["version"]
        other = cn_outreach.change(self.root, dict(POST, url=POST["url"] + "2"))["id"]

        def attach(pid):
            try:
                cn_trials.change(self.root, dict(action="link", id=trial, version=version, published_id=pid))
            except cn_trials.Conflict:
                return False
            return True

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(attach, [self.pid, other]), [True, False])
        result = self.get(trial)
        self.assertEqual(result["version"], version + 1)
        self.assertEqual(result["totals"]["posts"], 1)

    def test_reregistered_post_and_listing_cannot_recount_archived_totals(self):
        trial = self.create()
        self.replies("演示一下？")
        self.update(trial, "link", published_id=self.pid)
        self.manual(paid=2)
        self.start(trial, history=True)
        frozen = self.update(trial, "close", **CLOSE)
        cn_outreach.change(self.root, dict(action="delete", id=self.pid))
        xianyu.change(self.root, dict(action="delete", id=self.lid))
        post_id = cn_outreach.change(self.root, POST)["id"]
        self.lid = xianyu.change(self.root, dict(LISTING, url=LISTING["url"] + "&spm=share"))["id"]
        another = self.create()
        self.assertFalse(self.listing()["first_round"])
        with self.assertRaises(cn_trials.Conflict):
            self.update(another, "link", published_id=post_id)
        with self.assertRaises(cn_trials.Conflict):
            self.start(another)
        # The public page alone cannot establish the original paid count.
        public = dict(url=self.listing()["url"], checked_at=datetime.now(TZ).isoformat(), views=100)
        xianyu.record_checks(self.root, [xianyu.normalize_check(public)])
        with self.assertRaises(cn_trials.Conflict):
            self.start(another)
        self.manual(paid=2)
        with self.assertRaises(cn_trials.Conflict):
            self.start(another, history=True)
        self.assertEqual(self.start(another)["totals"]["paid"], 0)
        self.assertEqual(self.get(trial), frozen)

    def test_private_results_are_absent_from_public_reads_reports_and_upload(self):
        trial = self.create()
        self.update(trial, "link", published_id=self.pid)
        self.replies("私人回复内容")
        self.start(trial)
        self.manual(paid=1, revenue=19876.54, note="私人回填说明")
        self.update(trial, "close", **CLOSE)
        today = datetime.now(TZ).date().isoformat()
        (self.root / "reviews").mkdir(exist_ok=True)
        (self.root / "reviews" / (today + ".json")).write_text(
            json.dumps(dict(decision="无新变化", coverage="今日", items=[])), encoding="utf8")
        self.assertEqual(pipeline.execute("render", self.root)["status"], "ok")
        reports = self.root / "reports"
        self.assertTrue((reports / "aliyun/index.html").is_file())
        public = json.dumps(xianyu.public_feed(self.root), ensure_ascii=False)
        sheet = dsh.change(self.root, {"action": "generate"})["pending"]
        self.assertTrue(sheet["cn_check"] and sheet["xianyu_check"])
        public += json.dumps(sheet, ensure_ascii=False)
        for path in reports.rglob("*"):
            if path.is_file():
                public += path.read_text(encoding="utf8")
        for text in (TRIAL["hypothesis"], CLOSE["conclusion"], "私人回填说明",
                     "私人回复内容", "私人跟进草稿", "19876.54"):
            self.assertNotIn(text, public)
