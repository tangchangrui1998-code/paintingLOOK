"""DSH domestic hand-off: validation, idempotent import and review-queue projection."""
import json
import tempfile
import unittest
from pathlib import Path

from backend import database, domestic, pipeline, store


NOTE = {
    "platform": "小红书",
    "url": "https://www.xiaohongshu.com/explore/6ab4c0fe0000000018013b8f?xsec_token=abc&xsec_source=",
    "title": "AI 视频接单报价",
    "excerpt": "15 秒内 100 元/条，30 秒内 200 元/条。",
    "published_at": "2026-12-24T09:00:00+08:00",
    "query": "AI视频 接单",
    "metrics": {"likes": 106, "collects": 87, "comments": 191},
    "tags": ["AI视频", "AI短剧"],
}

LISTING = {
    "platform": "闲鱼",
    "url": "https://www.goofish.com/item?id=1044690701501",
    "title": "帮做视频，什么视频都能做",
    "excerpt": "¥1 包邮，724 人想要，2865 浏览。",
    "published_at": "2026-12-23",
    "query": "AI视频代做",
    "metrics": {"wants": 724, "views": 2865},
}


class ParsingTest(unittest.TestCase):
    def test_accepts_array_object_and_json_lines(self):
        for payload in (json.dumps([NOTE, LISTING]),
                        json.dumps({"items": [NOTE, LISTING]}, ensure_ascii=False),
                        json.dumps(NOTE, ensure_ascii=False) + "\n" + json.dumps(LISTING, ensure_ascii=False)):
            records = domestic.loads(payload)
            self.assertEqual([r["platform"] for r in records], ["小红书", "闲鱼"])
            self.assertEqual(records[0]["url"], NOTE["url"])
            self.assertIn("采集记录 · 检索：AI视频 接单", records[0]["excerpt"])
            self.assertIn("赞 106 · 藏 87 · 评 191", records[0]["excerpt"])
            self.assertIn("#AI视频 #AI短剧", records[0]["excerpt"])

    def test_rejects_wrong_shape_or_hosts(self):
        bad = [
            dict(NOTE, platform="微博"),
            dict(NOTE, url="http://www.xiaohongshu.com/explore/1"),
            dict(NOTE, url="https://evil.example/explore?next=xiaohongshu.com"),
            dict(NOTE, url="https://www.xiaohongshu.com.evil.example/explore/1"),
            dict(NOTE, title=""),
            dict(NOTE, title="长" * 301),
            dict(NOTE, excerpt=""),
            dict(NOTE, extra="not allowed"),
            dict(NOTE, metrics={"claps": 1}),
            dict(NOTE, metrics={"likes": -1}),
            dict(NOTE, metrics={"likes": "106"}),
            dict(NOTE, tags=["t" + str(i) for i in range(11)]),
            dict(NOTE, published_at="3 小时前"),
            dict(NOTE, published_at="2026-12-24T09:00:00"),
        ]
        for record in bad:
            with self.subTest(record=record):
                with self.assertRaises(domestic.Invalid):
                    domestic.loads(json.dumps([record], ensure_ascii=False))

    def test_rejects_empty_file_and_reports_item_number(self):
        for text in ("", "[]", '{"items":[]}', "not json"):
            with self.assertRaises(domestic.Invalid):
                domestic.loads(text)
        with self.assertRaisesRegex(domestic.Invalid, "第 2 条"):
            domestic.loads(json.dumps([NOTE, dict(NOTE, platform="微博")], ensure_ascii=False))

    def test_excerpt_fits_the_limit_and_keeps_meta(self):
        record = dict(NOTE, excerpt="长" * 900, tags=["标签" + str(i) for i in range(10)])
        normalized = domestic.loads(json.dumps(record, ensure_ascii=False))[0]
        self.assertLessEqual(len(normalized["excerpt"]), domestic.MAX_EXCERPT)
        self.assertTrue(normalized["excerpt"].endswith("#标签9"))
        self.assertIn("…\n\n采集记录", normalized["excerpt"])


class IngestTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.root.joinpath("dashboard.html.in").write_text("<html>__DATA__</html>", encoding="utf8")
        self.records = domestic.loads(json.dumps([NOTE, LISTING], ensure_ascii=False))

    def ingest(self, records=None):
        return pipeline.execute("ingest", self.root, records=records or self.records)

    def test_ingest_creates_reviewable_observations_and_receipts(self):
        result = self.ingest()
        self.assertEqual(result["status"], "ok")
        self.assertIn("小红书 1 条 · 新增 1", result["summary"])
        self.assertIn("闲鱼 1 条 · 新增 1", result["summary"])
        self.assertIn("新增观察 2 条", result["summary"])
        with database.session(self.root) as db:
            listed = store.list_items(db, size=10, root=self.root)
            self.assertEqual(listed["total"], 2)
            self.assertEqual({i["source"] for i in listed["items"]}, {"小红书", "闲鱼"})
            self.assertEqual({i["kind"] for i in listed["items"]}, {"平台讨论", "交易信号"})
            self.assertTrue(all(i["ai_status"] == "excluded" for i in listed["items"]))
            self.assertTrue(all(i["domain"] == "视频与剪辑" for i in listed["items"]))
            note = next(i for i in listed["items"] if i["source"] == "小红书")
            self.assertEqual(note["date"], "2026-12-24")
            self.assertIn("检索：AI视频 接单", note["excerpt"])
            listing = next(i for i in listed["items"] if i["source"] == "闲鱼")
            self.assertEqual(listing["date"], "2026-12-23")
            runs = {r["source"]: dict(r) for r in db.execute(
                "SELECT * FROM runs WHERE id IN (SELECT max(id) FROM runs GROUP BY source)")}
            self.assertEqual(runs["小红书"]["added"], 1)
            self.assertEqual(runs["闲鱼"]["examined"], 1)
            status = pipeline.status(db, self.root)
            self.assertIn("小红书", {s["source"] for s in status["sources"]})
            self.assertEqual(status["last_run"]["action"], "ingest")
            self.assertEqual(status["last_run"]["status"], "ok")

    def test_reimport_updates_text_without_duplicate_observations(self):
        self.ingest()
        again = self.ingest()
        self.assertEqual(again["status"], "ok")
        self.assertIn("小红书 1 条 · 新增 0", again["summary"])
        with database.session(self.root) as db:
            self.assertEqual(store.list_items(db, size=10, root=self.root)["total"], 2)
            note = next(i for i in store.list_items(db, size=10, root=self.root)["items"]
                        if i["source"] == "小红书")
            self.assertEqual(note["revision"], 1)
            self.assertEqual(store.history(db, note["id"])["evidence"][0]["revision"], 1)
        changed = [dict(record) for record in self.records]
        changed[0] = dict(changed[0], excerpt="15 秒内 120 元/条。")
        changed[0]["excerpt"] = domestic._compose("15 秒内 120 元/条。", domestic._meta(
            "AI视频 接单", {"likes": 106, "collects": 87, "comments": 191}, ["AI视频", "AI短剧"]))
        third = self.ingest(changed)
        self.assertIn("新增 0", third["summary"])
        with database.session(self.root) as db:
            listed = store.list_items(db, size=10, root=self.root)
            note = next(i for i in listed["items"] if i["source"] == "小红书")
            self.assertEqual(note["revision"], 2)
            self.assertEqual(len(store.history(db, note["id"])["evidence"]), 2)

    def test_missing_published_day_keeps_the_existing_date(self):
        self.ingest()
        first = domestic.loads(json.dumps([NOTE], ensure_ascii=False))[0]
        undated = [dict(first, published=None)]
        self.ingest(undated)
        with database.session(self.root) as db:
            note = next(i for i in store.list_items(db, size=10, root=self.root)["items"]
                        if i["source"] == "小红书")
            self.assertEqual(note["date"], "2026-12-24")
            self.assertEqual(note["revision"], 1)

    def test_date_only_uses_beijing_noon_and_utc_time_is_converted_back(self):
        record = domestic.loads(json.dumps([
            dict(LISTING, published_at="2026-12-23"),
            dict(NOTE, published_at="2026-12-24T00:30:00+08:00"),
        ], ensure_ascii=False))
        self.assertEqual(record[0]["published"], "2026-12-23T04:00:00+00:00")
        self.ingest(record)
        with database.session(self.root) as db:
            listed = store.list_items(db, size=10, root=self.root)
            by_source = {i["source"]: i for i in listed["items"]}
            self.assertEqual(by_source["闲鱼"]["date"], "2026-12-23")
            self.assertEqual(by_source["小红书"]["date"], "2026-12-24")

    def test_empty_records_cannot_start_an_ingest_job(self):
        with self.assertRaises(ValueError):
            pipeline.execute("ingest", self.root, records=[])
        database.initialize(self.root)
        with database.session(self.root) as db:
            self.assertEqual(pipeline.runs(db), [])


if __name__ == "__main__":
    unittest.main()
