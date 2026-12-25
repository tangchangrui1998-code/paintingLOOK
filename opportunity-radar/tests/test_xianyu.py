"""Xianyu trial-price validation: listing registration, DSH snapshots and manual outcomes."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.message import Message
from io import BytesIO
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from backend import database, xianyu
from backend.common import TZ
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
        before = (datetime.now(TZ) - timedelta(hours=1)).isoformat()
        xianyu.record_checks(self.root, [xianyu.normalize_check(dict(CHECK, checked_at=before))])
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

    def test_latest_by_event_time_and_inclusive_cutoff(self):
        checks = [
            dict(url=URL, checked_at="2026-12-20T10:00:00Z", views=200),
            dict(url=URL, checked_at="2026-12-20T10:00:00+08:00", views=100, likes=1),
            dict(url=URL, checked_at="2026-12-20T18:00:00+08:00", views=201),
            dict(url=URL, checked_at="2026-12-20T18:00:00.000001+08:00", wants=3),
            dict(url=URL, checked_at="2026-12-20T15:00:00+08:00", views=150),
        ]
        xianyu.record_checks(self.root, xianyu.loads(json.dumps(checks)))
        item = self.feed()
        self.assertEqual(item["metrics"], {"views": 201, "likes": 1, "wants": 3})
        self.assertEqual(item["updated_at"], checks[3]["checked_at"])
        self.assertEqual(item["history"][1]["metrics"], {"views": 201})
        with database.session(self.root) as db:
            self.assertEqual(xianyu.latest_metrics(db, self.listing_id, checks[0]["checked_at"]),
                             {"views": 201, "likes": 1})
            self.assertEqual(xianyu.latest_metrics(db, self.listing_id, "2026-12-19T00:00:00Z"), {})
            with self.assertRaises(xianyu.Invalid):
                xianyu.latest_metrics(db, self.listing_id, "2026-12-19T00:00:00")

    def test_full_metrics_outlive_the_history_window_and_public_handoff_is_minimal(self):
        xianyu.change(self.root, dict(action="metrics", id=self.listing_id, paid=1, revenue=19.9, note="私人备注"))
        start = datetime.now(TZ) + timedelta(seconds=1)
        checks = [dict(url=URL, checked_at=(start + timedelta(seconds=i)).isoformat(),
                       views=i, note="公开快照备注") for i in range(31)]
        checks[0]["wants"] = 0
        xianyu.record_checks(self.root, xianyu.loads(json.dumps(checks)))
        item = self.feed()
        self.assertEqual(len(item["history"]), 30)
        self.assertEqual(item["history_count"], 32)
        self.assertEqual(item["metrics"], {"views": 30, "wants": 0, "paid": 1, "revenue": 19.9})
        self.assertEqual(xianyu.public_feed(self.root), {"items": [{
            "id": self.listing_id, "url": URL, "checked_at": checks[-1]["checked_at"],
            "metrics": {"views": 30, "wants": 0},
        }]})

    def test_replay_concurrent_and_batch_rollback(self):
        snapshot = xianyu.normalize_check(CHECK)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: xianyu.record_checks(self.root, [snapshot, snapshot]), range(2)))
        self.assertEqual(sum(result["added"] for result in results), 1)
        self.assertEqual(self.feed()["history_count"], 1)
        with self.assertRaises(xianyu.Invalid):
            xianyu.record_checks(self.root, [
                xianyu.normalize_check(dict(CHECK, views=3000)),
                xianyu.normalize_check(dict(CHECK, url=URL + "9")),
            ])
        self.assertEqual(self.feed()["history_count"], 1)

    def test_manual_edits_conflict_only_on_dirty_fields(self):
        edit = dict(action="metrics", id=self.listing_id, chats=4, expected={"chats": None})
        xianyu.change(self.root, edit)
        xianyu.change(self.root, dict(action="metrics", id=self.listing_id, paid=1, expected={"paid": None}))
        with self.assertRaises(xianyu.Conflict):
            xianyu.change(self.root, dict(edit, chats=5))
        with self.assertRaises(xianyu.Invalid):
            xianyu.change(self.root, dict(edit, expected={}))
        with self.assertRaises(xianyu.Invalid):
            xianyu.change(self.root, dict(edit, expected={"chats": False}))
        self.assertEqual(self.feed()["metrics"], {"chats": 4, "paid": 1})
        xianyu.change(self.root, dict(edit, chats=6, expected={"chats": 4}))
        self.assertEqual(self.feed()["metrics"], {"chats": 6, "paid": 1})

    def test_deleted_id_cannot_target_replacement(self):
        xianyu.change(self.root, dict(action="delete", id=self.listing_id))
        database.initialize(self.root)
        new = xianyu.change(self.root, dict(LISTING, url=URL + "2"))
        self.assertGreater(new["id"], self.listing_id)
        with self.assertRaises(LookupError):
            xianyu.change(self.root, dict(action="metrics", id=self.listing_id, paid=1))
        self.assertEqual(self.feed()["metrics"], {})

    def test_upgrade_preserves_existing_listings_and_prices(self):
        xianyu.record_checks(self.root, [xianyu.normalize_check(CHECK)])
        with database.session(self.root) as db, db:
            db.execute("DROP TABLE cn_xianyu_prices")
            db.executemany("""INSERT INTO cn_xianyu_listings(url,title,price,day,created_at)
                VALUES (?,'旧登记',1,'2026-12-20','2026-12-20T00:00:00Z')""",
                [(URL + str(i),) for i in range(100)])
        database.initialize(self.root)
        database.initialize(self.root)
        self.assertEqual(len(xianyu.feed(self.root)["items"]), 101)
        self.assertEqual(len(xianyu.public_feed(self.root)["items"]), 101)
        xianyu.change(self.root, dict(LISTING, title="标题更新"))
        xianyu.change(self.root, dict(LISTING, price=19.9))
        updated = xianyu.change(self.root, dict(LISTING, price=19.9, offer="提供两个版本"))["items"][-1]
        self.assertEqual(updated["id"], self.listing_id)
        self.assertEqual(updated["metrics"]["views"], CHECK["views"])
        self.assertEqual([p["price"] for p in updated["price_history"]], [19.9, 19.9, 1])
        self.assertEqual(updated["price_history"][0]["offer"], "提供两个版本")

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
