"""Read model contracts. No live collection, notebook edits or model calls."""
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from backend import database, monitor, store
from backend.ai import policy
from backend.common import TZ
from backend.store import overview
from backend.web import api

DAY = date(2026, 12, 24)
VIDEO = "视频与剪辑"
ISSUE = "https://github.com/Comfy-Org/ComfyUI/issues/"


class OverviewTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        database.initialize(self.root)
        session = database.session(self.root)
        self.db = session.__enter__()
        self.addCleanup(session.__exit__, None, None, None)

    def lead(self, number, age=0, source="GitHub", title=None):
        day = (DAY - timedelta(days=age)).isoformat()
        url = ISSUE + str(number)
        self.db.execute("INSERT INTO leads VALUES (?,?,?,?,?,?,?,?)", (
            url, source, day, title or f"Cannot batch translate subtitles in project {number}",
            "Video export", "", day, day))

    def test_window_boundaries_exclusions_and_daily_counts(self):
        for number, age in enumerate([-1, 0, 6, 7, 29, 30, 89, 90]):
            self.lead(number, age)
        self.lead(20, source="Product Hunt")
        repo = dict(id=1, name="demo/video", intro="Batch translate subtitles", day=str(DAY))
        store.sync(self.db, {}, {"repos": [repo]})
        for days, expected in [(7, 2), (30, 4), (90, 6)]:
            with self.subTest(days=days):
                data = overview.read(self.db, DAY, VIDEO, days)
                self.assertEqual(data["total"], expected)
                self.assertEqual(data["sources"], {"GitHub": expected})
                self.assertEqual(len(data["daily"]), days)
                self.assertEqual(data["daily"][0]["count"], 1)
                self.assertEqual(data["daily"][-1]["count"], 1)
                self.assertEqual(sum(d["count"] for d in data["daily"]), expected)
                self.assertEqual(len(data["evidence"]), expected)
                self.assertEqual(data["previous_start"], str(DAY - timedelta(days=2*days - 1)))
                self.assertEqual(data["previous_end"], str(DAY - timedelta(days=days)))
                topic, = data["groups"]
                self.assertEqual(topic["domain_total"], expected)
                self.assertEqual((topic["previous_domain_total"], topic["previous"]), (1, 1))
        empty = overview.read(self.db, DAY, "未分类")
        self.assertEqual(empty["total"], 0)
        self.assertEqual(empty["groups"], [])

    def test_prior_counts_match_monitor_and_distinguish_missing_samples(self):
        self.lead(1)
        self.lead(2, 6)
        self.lead(3, 1, title="Video keyboard shortcuts")
        duplicate = "Cannot batch translate subtitles in existing project"
        self.lead(4, 7, title=duplicate)
        self.lead(5, 13, title=duplicate)
        self.lead(6, 8, title="Video keyboard shortcuts")
        self.lead(7, 14)
        store.sync(self.db, {}, {})
        ids = {url: key for key, url in self.db.execute("SELECT id,url FROM observation_current")}
        rule = dict(id="test", domain=VIDEO, topic=VIDEO+"/subtitle-batch", include=[], exclude=[])

        def check(total, expected):
            result = overview.read(self.db, DAY, days=7)
            group, = result["groups"]
            self.assertEqual(group["domain_total"], 3)
            self.assertEqual(group["previous_domain_total"], total)
            self.assertEqual(group["previous"], expected)
            self.assertEqual(set(result["evidence"]), {ids[ISSUE+"1"], ids[ISSUE+"2"]})
            report = monitor.read(self.db, DAY, dict(days=7, rules=[rule]))
            match, = report["results"]
            self.assertEqual(set(group["ids"]), set(match["ids"]))
            self.assertEqual(match["previous_available"], expected is not None)
            self.assertEqual(match["previous"], expected or 0)
            for field in ("start", "end", "previous_start", "previous_end"):
                self.assertEqual(result[field], report[field])
            return group["score"]

        score = check(3, 1)  # One earlier task despite two reports of the same issue.
        store.review(self.db, ids[ISSUE+"4"], "user", "ignored", "", revision=1)
        store.set_domain(self.db, ids[ISSUE+"5"], "音频与语音", 1)
        self.assertEqual(check(1, 0), score)
        store.review(self.db, ids[ISSUE+"6"], "user", "ignored", "", revision=1)
        self.assertEqual(check(0, None), score)

    def test_payment_index_includes_singletons_but_not_mentions_or_private_fields(self):
        self.lead(1, 1, title="I paid $12 for a video tool.")
        self.lead(2, title="Video tool costs $12")
        self.lead(3, title="Video export")
        needs = [
            dict(source="GitHub", topic="视频剪辑", date=str(DAY - timedelta(days=2)),
                 note="用旧版剪辑工具", pay="已有支出", url=ISSUE+"3/"),
            dict(source="GitHub", topic="视频剪辑", date=str(DAY),
                 note="单独导出项目", pay="愿考虑付费", url=ISSUE+"4"),
        ]
        store.sync(self.db, {"needs": needs}, {})
        ids = {url: key for key, url in self.db.execute("SELECT id,url FROM observation_current")}
        for number in ("1", "2"):
            key = ids[ISSUE+number]
            fields = policy.public_fields(store.get_item(self.db, key))
            payload = dict(summary="使用视频工具", scenario="内部场景", problem="内部问题",
                           alternative="用表格逐项核对" if number == "1" else "未知", payment="I paid $12")
            result = policy.validate_output(json.dumps(payload), fields)
            store.save_analysis(self.db, key, "local", "1", result=result)
        entries = [ids[ISSUE+suffix] for suffix in ("4", "1", "3/")]
        changes = self.db.total_changes
        result = overview.read(self.db, DAY, VIDEO)
        self.assertEqual(self.db.total_changes, changes)
        self.assertEqual(result["groups"], [])
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["payment_ids"], entries)
        self.assertEqual(set(result["evidence"]), set(entries))
        refs = [result["evidence"][key] for key in entries]
        self.assertEqual([r["payment"] for r in refs], ["intent", "reported", "expense"])
        self.assertEqual([r["alternative"] for r in refs], ["", "用表格逐项核对", ""])
        self.assertEqual({r["domain"] for r in refs}, {VIDEO})
        self.assertNotIn("内部", json.dumps(result, ensure_ascii=False))
        store.review(self.db, entries[0], "user", "ignored", "", revision=1)
        store.set_domain(self.db, entries[1], "音频与语音", 1)
        self.assertEqual(overview.read(self.db, DAY, VIDEO)["payment_ids"], entries[2:])
        self.assertEqual(overview.read(self.db, DAY, "音频与语音")["payment_ids"], entries[1:2])

    def test_alternative_omits_placeholders_private_text_and_overlong_suffixes(self):
        for text in (None, "", "  未知。 ", "原文未提及", "暂无替代方案", "未说明", "N/A", "无",
                     "用 <b>表格</b>", "给 private@example.org 发邮件", "访问 https://example.org"):
            with self.subTest(text=text):
                self.assertEqual(overview._alternative({"alternative": text}), "")
        self.assertEqual(overview._alternative({"alternative": "逐条\n  核实"}), "逐条 核实")
        self.assertEqual(overview._alternative({"alternative": "字"*141}), "字"*139 + "…")

    def test_duplicate_link_manual_domain_and_privacy(self):
        self.lead(1)
        self.lead(2)
        need = dict(url=ISSUE+"1/", source="GitHub", date=str(DAY), topic="字幕排版与交付",
                    note="批量翻译字幕失败", pay="愿考虑付费")
        store.sync(self.db, {"needs": [need]}, {})
        result = overview.read(self.db, DAY)
        self.assertEqual(result["total"], 2)
        ids = result["groups"][0]["ids"]
        first, second = ids
        self.assertEqual(result["evidence"][first]["kind"], "需求证据")
        self.assertEqual(result["payment_ids"], [first])
        self.assertEqual(result["evidence"][second]["payment"], "")
        store.review(self.db, second, "user", "research", "PRIVATE_NOTE", revision=1)
        store.review(self.db, first, "codex", "watch", "PRIVATE_NOTE", revision=1)
        self.db.execute("INSERT INTO private_notebooks VALUES ('interviews',1,'PRIVATE_NOTE',NULL,NULL)")
        changes = self.db.total_changes
        data = overview.read(self.db, DAY, VIDEO)
        self.assertEqual(self.db.total_changes, changes)
        self.assertEqual(data["pending"], 1)
        self.assertNotIn("PRIVATE_NOTE", json.dumps(data))
        for key, ref in data["evidence"].items():
            original = store.get_item(self.db, key)
            for field in ("identity", "fingerprint", "revision", "title", "url"):
                self.assertEqual(ref[field], original[field])
        raw = self.db.execute("SELECT id FROM observations WHERE identity=?", ("lead:"+ISSUE+"1",)).fetchone()[0]
        store.set_domain(self.db, raw, "音频与语音", 1)
        self.assertEqual(overview.read(self.db, DAY, "音频与语音")["total"], 1)
        self.assertFalse(overview.read(self.db, DAY)["groups"])
        store.review(self.db, raw, "user", "ignored", "暂缓", revision=1)
        self.assertEqual(overview.read(self.db, DAY)["total"], 1)

    def test_endpoint_scopes_and_strict_queries(self):
        self.lead(1)
        self.lead(2, 8)
        store.sync(self.db, {}, {})
        with patch.object(api, "datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 24, 0, 15, tzinfo=TZ)
            status, result = api.get(self.root, "/api/overview")
            self.assertEqual(status, 200)
            self.assertEqual(result["end"], str(DAY))
            self.assertEqual(result["days"], 30)
            self.assertEqual(len(result["groups"]), 1)
            self.assertEqual(result["previous_end"], str(DAY - timedelta(days=30)))
            self.assertIsNone(result["groups"][0]["previous"])
            self.assertEqual(result["payment_ids"], [])
            clock.now.assert_called_once_with(TZ)
            path = "/api/overview?" + urlencode(dict(days=7, domain=VIDEO))
            status, result = api.get(self.root, path)
            self.assertEqual((status, result["total"], result["groups"]), (200, 1, []))
        for bad in ["days=1", "days=0", "days=", "days=30&days=7", "x=1", "days=7&domain=all&x=1",
                    "domain=", "domain=bad", "domain=all&domain=all", "days"]:
            self.assertEqual(api.get(self.root, "/api/overview?" + bad)[0], 400, bad)
