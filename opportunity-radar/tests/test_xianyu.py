"""Xianyu trial-price validation: listing registration, DSH snapshots and manual outcomes."""
from email.message import Message
from io import BytesIO
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from backend import database, xianyu
from backend.web import api


URL = "https://www.goofish.com/item?id=1044690701501"
LISTING = {
    "action": "register", "url": URL, "title": "帮做视频，什么视频都能做",
    "price": 1, "offer": "¥1 起，按需求报价", "day": "2026-12-24",
}
CHECK = {
    "url": URL, "checked_at": "2026-12-24T14:20:00+08:00",
    "views": 2865, "wants": 724, "likes": 12, "comments": 3,
    "note": "登录态下读取到的公开数字",
}


class XianyuTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        database.initialize(self.root)
        self.registered = xianyu.change(self.root, LISTING)
        self.listing_id = self.registered["id"]

    def feed(self):
        return xianyu.feed(self.root)["items"][0]

    def test_register_listing_and_update_same_url(self):
        item = self.feed()
        self.assertEqual(item["title"], "帮做视频，什么视频都能做")
        self.assertEqual(item["price"], 1)
        self.assertEqual(item["metrics"], {})
        again = xianyu.change(self.root, dict(LISTING, title="新标题", price=19.9))
        self.assertEqual(again["id"], self.listing_id)
        self.assertEqual(len(again["items"]), 1)
        self.assertEqual(again["items"][0]["title"], "新标题")
        self.assertEqual(again["items"][0]["price"], 19.9)

    def test_record_public_check_merges_metrics_and_history(self):
        result = xianyu.record_checks(self.root, xianyu.loads(json.dumps([CHECK], ensure_ascii=False)))
        self.assertEqual(result, {"checked": 1, "added": 1})
        item = self.feed()
        self.assertEqual(item["metrics"], {"views": 2865, "wants": 724, "likes": 12, "comments": 3})
        self.assertEqual(item["history"][0]["source"], "dsh")
        self.assertEqual(item["history"][0]["note"], "登录态下读取到的公开数字")
        item = self.feed()
        self.assertEqual(item["updated_at"], "2026-12-24T14:20:00+08:00")

        second = dict(CHECK, checked_at="2026-12-24T15:20:00+08:00", views=2900, wants=730)
        xianyu.record_checks(self.root, xianyu.loads(json.dumps([second], ensure_ascii=False)))
        item = self.feed()
        self.assertEqual(item["metrics"], {"views": 2900, "wants": 730, "likes": 12, "comments": 3})
        self.assertEqual(len(item["history"]), 2)

    def test_manual_backfill_merges_with_public_metrics(self):
        xianyu.record_checks(self.root, xianyu.loads(json.dumps([CHECK], ensure_ascii=False)))
        result = xianyu.change(self.root, {
            "action": "metrics", "id": self.listing_id,
            "chats": 5, "orders": 1, "paid": 1, "refunds": 0, "revenue": 19.9,
            "note": "10-12 一人付款",
        })
        item = result["items"][0]
        self.assertEqual(item["metrics"]["chats"], 5)
        self.assertEqual(item["metrics"]["revenue"], 19.9)
        self.assertEqual(item["metrics"]["views"], 2865)
        self.assertEqual(item["history"][0]["source"], "user")
        self.assertEqual(item["history"][0]["note"], "10-12 一人付款")
        self.assertEqual(item["history"][0]["metrics"], {
            "chats": 5, "orders": 1, "paid": 1, "refunds": 0, "revenue": 19.9,
        })
        second = xianyu.change(self.root, {"action": "metrics", "id": self.listing_id, "paid": 2})
        self.assertEqual(second["items"][0]["metrics"]["paid"], 2)
        self.assertEqual(second["items"][0]["metrics"]["chats"], 5)
        self.assertEqual(len(second["items"][0]["history"]), 3)

    def test_validation(self):
        bad_listing = [
            dict(LISTING, url="https://evil.example/item?id=1"),
            dict(LISTING, url="http://www.goofish.com/item?id=1"),
            dict(LISTING, title=""),
            dict(LISTING, price=-1),
            dict(LISTING, price="1"),
            dict(LISTING, price=True),
            dict(LISTING, day="12-24"),
            dict(LISTING, extra="x"),
        ]
        for item in bad_listing:
            with self.subTest(item=item), self.assertRaises(xianyu.Invalid):
                xianyu.change(self.root, item)
        bad_check = [
            dict(CHECK, url="https://evil.example/x"),
            dict(CHECK, checked_at="2026-12-24T14:20:00"),
            dict(CHECK, views="2865"),
            dict(CHECK, extra="x"),
            {k: v for k, v in CHECK.items() if k in ("url", "checked_at")},
        ]
        for item in bad_check:
            with self.subTest(item=item), self.assertRaises(xianyu.Invalid):
                xianyu.loads(json.dumps([item], ensure_ascii=False))
        with self.assertRaises(xianyu.Invalid):
            xianyu.record_checks(self.root, xianyu.loads(json.dumps(
                [dict(CHECK, url="https://www.goofish.com/item?id=999")], ensure_ascii=False)))
        bad_manual = [
            {"action": "metrics", "id": self.listing_id, "chats": -1},
            {"action": "metrics", "id": self.listing_id, "chats": 1.5},
            {"action": "metrics", "id": self.listing_id, "views": 10},
            {"action": "metrics", "id": self.listing_id, "revenue": -1},
            {"action": "metrics", "id": self.listing_id},
            {"action": "metrics", "id": 999, "chats": 1},
        ]
        for item in bad_manual:
            with self.subTest(item=item), self.assertRaises((xianyu.Invalid, LookupError)):
                xianyu.change(self.root, item)

    def test_delete_listing_cascades_checks(self):
        xianyu.record_checks(self.root, xianyu.loads(json.dumps([CHECK], ensure_ascii=False)))
        result = xianyu.change(self.root, {"action": "delete", "id": self.listing_id})
        self.assertEqual(result["items"], [])
        with database.session(self.root) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM cn_xianyu_checks").fetchone()[0], 0)
        with self.assertRaises(LookupError):
            xianyu.change(self.root, {"action": "delete", "id": self.listing_id})

    def test_http_contract(self):
        status, body = api.get(self.root, "/api/xianyu")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["items"]), 1)
        self.assertEqual(api.get(self.root, "/api/xianyu?x=1")[0], 404)

        data = json.dumps({"action": "metrics", "id": self.listing_id, "chats": 2},
                          ensure_ascii=False).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(data))
        request = SimpleNamespace(path="/api/xianyu", rfile=BytesIO(data), headers=headers)
        status, body = api.post(request, self.root)
        self.assertEqual(status, 200)
        self.assertEqual(body["items"][0]["metrics"]["chats"], 2)

        bad = json.dumps({"action": "register", "url": "https://evil.example/x"}, ensure_ascii=False).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(bad))
        request = SimpleNamespace(path="/api/xianyu", rfile=BytesIO(bad), headers=headers)
        self.assertEqual(api.post(request, self.root)[0], 400)


if __name__ == "__main__":
    unittest.main()
