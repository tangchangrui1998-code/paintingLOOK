"""Synthetic workspace snapshots. No collection, service or production database."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from backend import database, store
from backend.reports import domains
from backend.store.categories import DOMAINS


VIDEO = "视频与剪辑"
DOCS = "文档与数据"
REPO = "https://github.com/example/demo"
DOC = "https://news.ycombinator.com/item?id=123"
CLIP = "https://news.ycombinator.com/item?id=456"


class DomainProjectionTest(TestCase):
    def setUp(self):
        lookup = {DOC: DOCS, REPO: DOCS, "https://example.org/tool/": DOCS,
                  "https://example.org/case": DOCS}
        mock = patch.object(store, "domains_by_url", return_value=lookup)
        self.lookup = mock.start()
        self.addCleanup(mock.stop)
        self.payload = dict(
            today="2026-12-23", sources=[dict(source="GitHub", added=37)],
            leads=[dict(title="video", excerpt="", url=DOC),
                   dict(title="video", excerpt="", url=CLIP),
                   dict(title="Something", excerpt="", url="https://example.org/other")],
            needs=[dict(topic="导出", note="视频", url=DOC),
                   dict(topic="导出", note="视频", url=CLIP)],
            discovery=dict(status=dict(problems=["partial"]),
                           repos=[dict(id=2, name="example/demo", intro="video"),
                                  dict(id=3, name="x/demo", intro="video", introZh="视频剪辑")],
                           income=[dict(name="Demo", title="video", design="clip",
                                        urls=["https://example.org/case"], area="视频")]),
            products=[dict(name="X", url="https://example.org/tool", group="视频", feature="Video"),
                      dict(name="Y", url="https://example.org/y", group="视频", feature="Video")],
            changes=[dict(name="X", url="https://example.org/review"),
                     dict(name="Y", url="https://example.org/tool")],
            ideas=[dict(name="A", topic="交付", target="导出", links=[DOC]),
                   dict(name="B", topic="视频", target="剪辑", links=[DOC])],
            research=[dict(title="PDF 实测", summary="摘要"), dict(title="其他", summary="视频")],
            reviews=[dict(date="2026-12-23", decision="综合意见", coverage="全局统计", items=[
                dict(topic="导出", problem="无法导出", links=[["原文", DOC]]),
                dict(topic="视频", problem="崩溃", links=[["原文", CLIP]])]),
                dict(date="2026-12-21", decision="综合意见", coverage="全局统计", items=[])],
            weekly=[["2026-12-21", "综合周报"]],
        )

    def test_all_returns_original_without_lookup_and_unknown_is_rejected(self):
        self.assertIs(domains.project(None, self.payload, "all"), self.payload)
        for invalid in ["", "unknown", None]:
            with self.assertRaises(ValueError):
                domains.project(None, self.payload, invalid)
        self.lookup.assert_not_called()

    def test_saved_labels_win_for_same_source_and_preserve_other_views(self):
        before = deepcopy(self.payload)
        result = domains.project(None, self.payload, DOCS)
        self.assertEqual([r["url"] for r in result["leads"]], [DOC])
        self.assertEqual([r["url"] for r in result["needs"]], [DOC])
        self.assertEqual([r["name"] for r in result["products"]], ["X"])
        self.assertEqual([r["name"] for r in result["changes"]], ["X"])
        self.assertEqual(result["repo_domain_ids"], [2])
        self.assertEqual(domains.domain_for_repo(self.payload["discovery"]["repos"][0],
                                                self.lookup.return_value), DOCS)
        self.assertEqual(len(result["discovery"]["income"]), 1)
        self.assertEqual(result["discovery"]["status"], before["discovery"]["status"])
        self.assertEqual(result["sources"], before["sources"])
        self.assertEqual(self.payload, before)

    def test_reports_never_relabel_whole_day_or_week_as_a_single_domain(self):
        result = domains.project(None, self.payload, DOCS)
        self.assertEqual([r["name"] for r in result["ideas"]], ["A"])
        self.assertEqual([r["title"] for r in result["research"]], ["PDF 实测"])
        report, = result["reviews"]
        self.assertIn("摘录", report["decision"])
        self.assertNotIn("全局统计", report["coverage"])
        self.assertEqual([r["topic"] for r in report["items"]], ["导出"])
        self.assertEqual(result["weekly"], [])
        self.assertEqual(result["reviews"][0]["date"], "2026-12-23")

    def test_discovery_error_survives_a_successful_search_elsewhere(self):
        status = self.payload["discovery"]["status"]
        status.update(problems=[], by_domain={VIDEO: dict(problems=["timeout"]), DOCS: dict(problems=[])})
        video = domains.project(None, self.payload, VIDEO)
        docs = domains.project(None, self.payload, DOCS)
        self.assertEqual(video["discovery"]["status"]["problems"], ["timeout"])
        self.assertEqual(docs["discovery"]["status"]["problems"], [])
        self.assertIn("by_domain", status)

    def test_explicit_focus_keeps_daily_decision_and_zero_finding_days(self):
        mixed, empty = self.payload["reviews"]
        mixed["domain"] = empty["domain"] = VIDEO
        result = domains.project(None, self.payload, VIDEO)
        self.assertIn("摘录", result["reviews"][0]["decision"])
        self.assertEqual(result["reviews"][1], empty)
        mixed["items"] = mixed["items"][1:]
        self.assertEqual(domains.project(None, self.payload, VIDEO)["reviews"], [mixed, empty])
        self.assertEqual(domains.project(None, self.payload, DOCS)["reviews"], [])

    def test_labels_only_include_first_public_experiment_targets(self):
        self.lookup.return_value["https://example.org/historical"] = DOCS
        self.payload["cases"] = [{"url": "https://example.org/replies"}]
        self.payload["discovery"]["repos"].append(dict(name="x/private", private=True))
        self.payload["discovery"]["income"][0]["urls"].append("https://example.org/extra")
        self.payload["ideas"].extend([
            dict(name="图像", links=["https://example.org/idea", "https://example.org/citation"]),
            dict(name="无来源", topic="视频"),
        ])
        self.payload["reviews"][0]["items"].append(dict(
            topic="语音", links=[["发言", "https://example.org/post"], ["评论", "https://example.org/reply"]]))
        self.assertEqual(domains.labels(None, self.payload), {
            DOC: DOCS, CLIP: VIDEO, REPO: DOCS, "https://github.com/x/demo": VIDEO,
            "https://example.org/tool": DOCS, "https://example.org/y": VIDEO,
            "https://example.org/case": DOCS, "https://example.org/idea": "图像与设计",
            "https://example.org/post": "音频与语音",
        })

    def test_each_row_has_one_bucket_and_empty_lists_are_safe(self):
        results = [domains.project(None, self.payload, domain) for domain in DOMAINS]
        for key in ["leads", "needs", "ideas", "products", "changes", "research"]:
            self.assertCountEqual([item for r in results for item in r[key]], self.payload[key])
        self.assertCountEqual([i for r in results for i in r["repo_domain_ids"]], [2, 3])
        empty = domains.project(None, self.payload, "音频与语音")
        self.assertEqual(empty["reviews"], [])
        self.assertEqual(empty["discovery"]["repos"], [])
        self.assertEqual(empty["discovery"]["income"], [])
        self.assertEqual(len(domains.project(None, self.payload, "未分类")["leads"]), 1)
        video = domains.project(None, self.payload, VIDEO)
        self.assertEqual([r["url"] for r in video["leads"]], [CLIP])


class SavedDomainTest(TestCase):
    def test_real_in_memory_override_changes_workspace_and_experiment_default(self):
        db = database.connect(":memory:")
        self.addCleanup(db.close)
        repo = dict(name="example/demo", id=94, intro="Video editor", day="2026-12-23")
        payload = dict(discovery=dict(repos=[repo], income=[]), leads=[], needs=[],
                       products=[], ideas=[], research=[], changes=[], weekly=[], reviews=[])
        store.sync(db, {}, payload["discovery"])
        item, = store.list_items(db)["items"]
        self.assertEqual(domains.labels(db, payload), {REPO: VIDEO})
        store.set_domain(db, item["id"], DOCS, item["revision"])
        after = db.total_changes
        self.assertEqual(domains.labels(db, payload), {REPO: DOCS})
        self.assertEqual(domains.project(db, payload, DOCS)["repo_domain_ids"], [94])
        self.assertEqual(domains.project(db, payload, VIDEO)["repo_domain_ids"], [])
        self.assertEqual(db.total_changes, after)
