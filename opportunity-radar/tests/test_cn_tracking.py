"""Domestic reply checks: validation, dedupe, unread counts and read actions."""
from email.message import Message
from io import BytesIO
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from backend import cn_outreach, cn_tracking, database
from backend.web import api


URL = "https://www.xiaohongshu.com/explore/6b2c9da800000000260124d6"
PUBLISHED = {
    "action": "register", "platform": "小红书", "kind": "笔记",
    "url": URL, "title": "AI 视频返工最多的 3 个坑", "topic": "返工",
    "day": "2026-12-24",
}
CHECK = {
    "url": URL,
    "checked_at": "2026-12-24T14:00:00+08:00",
    "status": "ok",
    "metrics": {"likes": 12, "comments": 1, "views": 340},
    "replies": [
        {"author": "小 A", "text": "同问，请问后来解决了吗？", "posted_at": "12-24 13:30",
         "url": "https://www.xiaohongshu.com/explore/6b2c9da800000000260124d6",
         "draft": "还没完全解决。你那边是卡在哪一步？"},
    ],
}


class TrackingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        database.initialize(self.root)
        self.published = cn_outreach.change(self.root, PUBLISHED)

    def test_check_adds_reply_once_and_unread_count_tracks_it(self):
        checks = cn_tracking.loads(json.dumps([CHECK], ensure_ascii=False))
        result = cn_tracking.record(self.root, checks)
        self.assertEqual(result, {"checked": 1, "added": 1})
        inbox = cn_tracking.inbox(self.root)
        self.assertEqual(inbox["unread"], 1)
        item = inbox["items"][0]
        self.assertEqual(item["unread"], 1)
        self.assertEqual(item["replies"][0]["author"], "小 A")
        self.assertEqual(item["replies"][0]["draft"], "还没完全解决。你那边是卡在哪一步？")
        self.assertTrue(item["replies"][0]["unread"])
        self.assertEqual(item["checks"][0]["status"], "ok")
        self.assertEqual(item["checks"][0]["metrics"]["likes"], 12)

        again = cn_tracking.record(self.root, checks)
        self.assertEqual(again["added"], 0)
        self.assertEqual(cn_tracking.inbox(self.root)["unread"], 1)
        self.assertEqual(len(cn_tracking.inbox(self.root)["items"][0]["replies"]), 1)

        second = json.loads(json.dumps(CHECK, ensure_ascii=False))
        second["replies"][0]["text"] = "补充：我这边是字幕对不上"
        second["replies"][0]["draft"] = ""
        added = cn_tracking.record(self.root, cn_tracking.loads(json.dumps([second], ensure_ascii=False)))
        self.assertEqual(added["added"], 1)
        self.assertEqual(cn_tracking.inbox(self.root)["unread"], 2)

    def test_unavailable_check_is_recorded_without_reading_replies(self):
        failed = dict(CHECK, status="unavailable", note="需要重新登录", replies=[])
        cn_tracking.record(self.root, cn_tracking.loads(json.dumps([failed], ensure_ascii=False)))
        inbox = cn_tracking.inbox(self.root)
        self.assertEqual(inbox["unread"], 0)
        self.assertEqual(inbox["items"][0]["replies"], [])
        self.assertEqual(inbox["items"][0]["checks"][0]["note"], "需要重新登录")

    def test_read_one_item_and_all(self):
        extra = dict(CHECK, replies=CHECK["replies"] + [
            {"author": "小 B", "text": "这个清单有用", "posted_at": "12-24 13:40", "draft": ""},
        ])
        cn_tracking.record(self.root, cn_tracking.loads(json.dumps([extra], ensure_ascii=False)))
        inbox = cn_tracking.inbox(self.root)
        first, second = inbox["items"][0]["replies"]
        self.assertEqual(inbox["unread"], 2)

        after = cn_tracking.change(self.root, {"action": "read", "id": first["id"]})
        self.assertEqual(after["unread"], 1)
        self.assertFalse(after["items"][0]["replies"][0]["unread"])

        after = cn_tracking.change(self.root, {"action": "read", "published_id": inbox["items"][0]["id"]})
        self.assertEqual(after["unread"], 0)
        after = cn_tracking.change(self.root, {"action": "read"})
        self.assertEqual(after["unread"], 0)
        with self.assertRaises(LookupError):
            cn_tracking.change(self.root, {"action": "read", "id": 9999})
        with self.assertRaises(cn_tracking.Invalid):
            cn_tracking.change(self.root, {"action": "read", "id": "1"})

    def test_deleting_published_item_cascades_replies_and_checks(self):
        cn_tracking.record(self.root, cn_tracking.loads(json.dumps([CHECK], ensure_ascii=False)))
        cn_outreach.change(self.root, {"action": "delete", "id": self.published["id"]})
        inbox = cn_tracking.inbox(self.root)
        self.assertEqual(inbox["items"], [])
        self.assertEqual(inbox["unread"], 0)

    def test_validation(self):
        bad = [
            dict(CHECK, url=""),
            dict(CHECK, url="http://www.xiaohongshu.com/explore/1"),
            dict(CHECK, checked_at="2026-12-24T14:00:00"),
            dict(CHECK, status="error"),
            dict(CHECK, metrics={"likes": "12"}),
            dict(CHECK, note="x" * 501),
            dict(CHECK, replies=[{"text": ""}]),
            dict(CHECK, replies=[{"text": "x", "mood": "up"}]),
            dict(CHECK, extra="x"),
        ]
        for item in bad:
            with self.subTest(item=item), self.assertRaises(cn_tracking.Invalid):
                cn_tracking.loads(json.dumps([item], ensure_ascii=False))
        with self.assertRaisesRegex(cn_tracking.Invalid, "第 2 条"):
            cn_tracking.loads(json.dumps([CHECK, dict(CHECK, status="error")], ensure_ascii=False))
        with self.assertRaises(cn_tracking.Invalid):
            cn_tracking.record(self.root, cn_tracking.loads(json.dumps(
                [dict(CHECK, url="https://www.xiaohongshu.com/explore/000000000000000000000000")],
                ensure_ascii=False)))

    def test_http_contract_and_status_badge(self):
        checks = cn_tracking.loads(json.dumps([CHECK], ensure_ascii=False))
        cn_tracking.record(self.root, checks)
        with database.session(self.root) as db:
            self.assertEqual(cn_tracking.unread_count(db), 1)

        raw = json.dumps(CHECK, ensure_ascii=False).encode()
        # The HTTP request only carries normalized fields enough for the action below.
        read = json.dumps({"action": "read"}).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(read))
        request = SimpleNamespace(path="/api/cn-tracking", rfile=BytesIO(read), headers=headers)
        status, body = api.post(request, self.root)
        self.assertEqual(status, 200)
        self.assertEqual(body["unread"], 0)

        status, body = api.get(self.root, "/api/cn-tracking")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["items"]), 1)
        self.assertEqual(api.get(self.root, "/api/cn-tracking?x=1")[0], 404)
        self.assertTrue(raw)


if __name__ == "__main__":
    unittest.main()
