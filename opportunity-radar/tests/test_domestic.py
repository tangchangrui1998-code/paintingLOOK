"""DSH domestic hand-off: validation, idempotent import and review-queue projection."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from backend import database, domestic, pipeline, store
from backend.common import TZ, UTC, stamp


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
            dict(NOTE, platform=[]),
            dict(NOTE, url=NOTE["url"] + "\0"),
            dict(NOTE, url=NOTE["url"] + "\x7f"),
            dict(NOTE, url=NOTE["url"] + "\ud800"),
            dict(NOTE, url="https://www.xiaohongshu.com:invalid/explore/1"),
            dict(NOTE, tags=["x\ud800"]),
            dict(NOTE, published_at="9999-12-31T23:00:00Z"),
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

    def test_import_and_index_share_the_same_validation_boundary(self):
        database.initialize(self.root)
        with self.assertRaises(domestic.Invalid):
            self.ingest([self.records[0], dict(self.records[1], url=LISTING["url"] + "\0")])
        with patch("backend.pipeline.store.sync", side_effect=ValueError("bad evidence")):
            with self.assertRaisesRegex(ValueError, "bad evidence"):
                self.ingest()
        with database.session(self.root) as db:
            for table in ("leads", "domestic_sources", "domestic_snapshots", "observations", "runs"):
                self.assertEqual(db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)
        self.assertEqual(pipeline.execute("index", self.root)["status"], "ok")
        self.assertEqual(self.ingest()["status"], "ok")

    def test_token_and_counters_refresh_without_reopening_a_review(self):
        self.ingest([self.records[0]])
        with database.session(self.root) as db:
            first = store.list_items(db)["items"][0]
            store.review(db, first["id"], "user", "watch", "已核实", revision=1)
            store.set_domain(db, first["id"], "未分类", 1)
        url = NOTE["url"].replace("explore", "search_result").replace("abc", "new-token")
        fresh = dict(NOTE, url=url, query="新检索词", metrics={"likes": 110})
        self.assertIn("新增观察 0 条", self.ingest([domestic.normalize(fresh)])["summary"])
        pipeline.execute("index", self.root)
        with database.session(self.root) as db:
            self.assertEqual(store.list_items(db, unreviewed_by="user")["total"], 0)
            self.assertEqual(store.list_items(db, q="新检索词")["total"], 1)
            self.assertEqual(store.counts(db)["total"], 1)
            self.assertEqual(store.domains_by_url(db)[url], "未分类")
            item = store.get_item(db, first["id"])
            self.assertEqual((item["url"], item["revision"]), (url, 1))
            self.assertIn("赞 110", item["excerpt"])
            self.assertEqual(item["reviews"]["user"]["note"], "已核实")
            self.assertEqual(item["domestic"]["key"], "xhs:note:6ab4c0fe0000000018013b8f")
            self.assertEqual([s["metrics"]["likes"] for s in item["domestic"]["snapshots"]], [110, 106])
            history = store.history(db, item["id"])
            self.assertEqual(len(history["evidence"]), 1)
            self.assertEqual(history["domestic"], item["domestic"])
        self.ingest([domestic.normalize(dict(fresh, excerpt="内容完全变化"))])
        with database.session(self.root) as db:
            self.assertEqual(store.get_item(db, first["id"])["revision"], 2)
            self.assertEqual(store.list_items(db, unreviewed_by="user")["total"], 1)

    def test_detail_ids_distinguish_questions_answers_and_listings(self):
        question = "https://www.zhihu.com/question/111"
        items = [dict(NOTE, platform="知乎", url=url) for url in (
            question, question + "?utm_source=x", question + "/answer/77",
            "https://www.zhihu.com/answer/77", question + "/answer/88",
            "https://zhuanlan.zhihu.com/p/77")]
        items.extend([LISTING, dict(LISTING, url=LISTING["url"] + "&spm=test"),
                      dict(LISTING, url=LISTING["url"] + "2")])
        self.ingest([domestic.normalize(row) for row in items])
        with database.session(self.root) as db:
            result = store.list_items(db)
            self.assertEqual(result["total"], 6)
            self.assertEqual({item["domestic"]["key"] for item in result["items"]}, {
                "zhihu:question:111", "zhihu:answer:77", "zhihu:answer:88", "zhihu:article:77",
                "goofish:item:1044690701501", "goofish:item:10446907015012"})
        self.assertNotEqual(domestic.content_key("知乎", "https://www.zhihu.com/search?q=1"),
                            domestic.content_key("知乎", "https://www.zhihu.com/search?q=2"))

    def test_upgrade_keeps_review_identity_and_skips_previously_invalid_leads(self):
        database.initialize(self.root)
        note = self.records[0]
        with database.session(self.root) as db:
            def insert(url):
                db.execute("INSERT INTO leads VALUES (?,?,?,?,?,NULL,?,?)",
                           (url, note["platform"], note["published"], note["title"],
                            note["excerpt"], note["published"], note["published"]))
            insert(note["url"])
            insert(note["url"] + "other")
            store.sync(db, {}, {})
            previous = store.list_items(db)["items"][-1]
            store.review(db, previous["id"], "user", "watch", "保留审阅", revision=1)
            insert(note["url"] + "\0")
            db.commit()
        for _ in range(2):
            self.assertEqual(pipeline.execute("index", self.root)["status"], "ok")
        self.ingest([domestic.normalize(dict(NOTE, url=note["url"] + "new", metrics={"likes": 222}))])
        with database.session(self.root) as db:
            self.assertEqual(store.counts(db)["total"], 1)
            self.assertEqual(store.list_items(db)["total"], 1)
            item = store.get_item(db, previous["id"])
            self.assertEqual(item["revision"], 1)
            self.assertEqual(item["reviews"]["user"]["note"], "保留审阅")
            self.assertEqual(item["domestic"]["snapshots"][-1]["metrics"], NOTE["metrics"])
            self.assertEqual(db.execute("SELECT count(*) FROM domestic_inactive").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT count(*) FROM observations").fetchone()[0], 2)

    def test_only_the_uploadable_mirror_loses_temporary_parameters(self):
        now = datetime.now(UTC)
        self.ingest([domestic.normalize(dict(row, published_at=stamp(now))) for row in (
            NOTE, dict(LISTING, url=LISTING["url"] + "&spm=private-parameter"))])
        folder = self.root / "reviews"
        folder.mkdir(exist_ok=True)
        report = dict(decision=f"试验 [原文]({NOTE['url']}) 结尾", coverage="样本", items=[dict(
            topic="试验", problem="问题", alternative="方案", payment="支付", next="下一步",
            verdict="观察", links=[["原文", NOTE["url"]]])])
        (folder / (now.astimezone(TZ).date().isoformat() + ".json")).write_text(json.dumps(report))
        pipeline.execute("render", self.root)
        local = (self.root / "reports/index.html").read_text()
        mirror = (self.root / "reports/aliyun/index.html").read_text()
        self.assertIn(NOTE["url"], local)
        self.assertIn("private-parameter", local)
        self.assertIn(LISTING["url"], mirror)
        self.assertIn(") 结尾", mirror)
        self.assertNotIn("xsec_token", mirror)
        self.assertNotIn("private-parameter", mirror)
        self.assertTrue(mirror.startswith("<!-- domestic-radar-static-v1 -->"))

    def test_empty_records_cannot_start_an_ingest_job(self):
        with self.assertRaises(ValueError):
            pipeline.execute("ingest", self.root, records=[])
        database.initialize(self.root)
        with database.session(self.root) as db:
            self.assertEqual(pipeline.runs(db), [])


if __name__ == "__main__":
    unittest.main()
