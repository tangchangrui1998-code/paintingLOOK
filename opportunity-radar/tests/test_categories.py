"""Local display-only categories and Chinese descriptions, with synthetic evidence."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend import database, store
from backend.common import write


class CategoriesTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = database.connect(":memory:")
        self.addCleanup(self.db.close)
        self.descriptions = self.root / "intel/repo-zh.json"

    def lead(self, n, title, source="GitHub"):
        url = f"https://github.com/example/tool/issues/{n}" if source == "GitHub" else (
            f"https://news.ycombinator.com/item?id={n}")
        self.db.execute("INSERT INTO leads VALUES (?,?,?,?,?,?,?,?)",
                        (url, source, "2026-09-09T01:00:00Z", title, "", "open", "", ""))

    def test_comment_is_more_specific_than_story_or_broad_technology(self):
        self.lead(1, "AI video", "Hacker News")
        self.db.execute("UPDATE leads SET excerpt='AI invoice export'")
        store.sync(self.db, {}, {})
        row, = store.list_items(self.db)["items"]
        self.assertEqual(row["domain"], "运营与商业")
        self.assertIn("支付", row["intro_zh"])

    def test_comfyui_comment_uses_video_context_without_overriding_other_tasks(self):
        url = "https://news.ycombinator.com/item?id=1"
        for text, domain in [("I batch these in ComfyUI", "视频与剪辑"),
                             ("ComfyUI photo export", "图像与设计")]:
            self.assertEqual(store.categories.automatic("", "AI video", text, url), domain)
        self.assertEqual(store.categories.automatic("", "AI", "ComfyUI", url), "AI 与自动化")

    def test_filter_applies_before_pagination_and_combines_with_other_filters(self):
        self.lead(1, "Batch export of video clips")
        self.lead(2, "How can I export subtitles?")
        self.lead(3, "Video export", "Hacker News")
        for n in range(4, 45):
            self.lead(n, "Awesome service")
        store.sync(self.db, {}, {})
        query = dict(domain="视频与剪辑", q="EXPORT", source="GitHub", ai="pending", size=1)
        first = store.list_items(self.db, **query)
        self.assertEqual(first["total"], 2)
        self.assertIn("未分类", first["domains"])
        second = store.list_items(self.db, page=2, **query)
        self.assertNotEqual(first["items"][0]["id"], second["items"][0]["id"])
        for record in (first, second):
            row, = record["items"]
            self.assertEqual(row["domain"], "视频与剪辑")
            self.assertIn("导出", row["intro_zh"])
            self.assertEqual(row["intro_source"], "关键词提示")
            self.assertIsNone(row["analysis"])
        unknown = store.list_items(self.db, domain="未分类")
        self.assertEqual(unknown["total"], 41)
        self.assertEqual(unknown["items"][0]["intro_source"], "待补充")
        with self.assertRaises(ValueError):
            store.list_items(self.db, domain="nonexistent")

    def test_repository_description_uses_id_and_does_not_modify_source_or_reviews(self):
        repo = dict(id=81, name="example/tool", day="2026-09-09", intro="A simple tool")
        store.sync(self.db, {}, {"repos": [repo]})
        item, = store.claim_candidates(self.db, 1)
        result = dict(summary="初筛说明", tags=[], alternative="", scenario="", problem="", payment="")
        store.save_analysis(self.db, item["id"], "demo", "demo", result)
        write(self.descriptions, json.dumps({"82": {"summary": "另一个同名仓库"}}))
        self.assertEqual(store.get_item(self.db, item["id"], root=self.root)["intro_source"], "模型初筛")
        write(self.descriptions, json.dumps({"81": {"summary": "整理播客中的语音片段。"}}))
        before = self.db.total_changes
        page = store.list_items(self.db, root=self.root, domain="音频与语音", q="播客")
        row, = page["items"]
        self.assertEqual(self.db.total_changes, before)
        self.assertEqual(row, store.get_item(self.db, item["id"], root=self.root))
        self.assertEqual(row["intro_zh"], "整理播客中的语音片段。")
        self.assertEqual(row["intro_source"], "仓库简介")
        self.assertEqual(row["excerpt"], repo["intro"])
        self.assertEqual(row["analysis"], result)
        saved = store.review(self.db, item["id"], "user", "watch", "私人判断 · 视频", root=self.root)
        self.assertEqual(saved["domain"], row["domain"])
        self.assertEqual(saved["intro_zh"], row["intro_zh"])
        self.assertEqual(saved["revision"], 1)
        write(self.descriptions, "broken")
        fallback = store.get_item(self.db, item["id"], root=self.root)
        self.assertEqual(fallback["intro_zh"], result["summary"])
        self.assertEqual(fallback["domain"], "未分类")

    def test_chinese_ledger_excerpt_without_new_machine_draft(self):
        need = dict(url="https://example.org/1", date="2026-09-08", source="Reddit",
                    topic="表格", note="需要批量生成表格。", pay="未核实付费")
        store.sync(self.db, {"needs": [need]}, {})
        row, = store.list_items(self.db, domain="文档与数据")["items"]
        self.assertEqual(row["intro_zh"], need["note"])
        self.assertEqual(row["intro_source"], "资料摘录")
        self.assertEqual(row["ai_status"], "excluded")
        self.assertFalse(store.claim_candidates(self.db, 1))
