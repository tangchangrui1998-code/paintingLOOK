"""In-memory regression tests for collecting, extracting and reviewing observations."""
from datetime import datetime, timedelta
import sqlite3
import unittest
from unittest.mock import patch

from backend import database, store
from backend.common import UTC


ISSUE = "https://github.com/example/demo/issues/1"
DAY = "2026-10-10"
REPO = dict(id=7, name="example/tool", intro="Batch processing", stars=3, day=DAY)
ANALYSIS = dict(summary="批量生成", scenario="视频创作", problem="文件名重复",
                alternative="未知", payment="未知", tags=["命名", "批量"])


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.db = database.connect(":memory:")
        self.addCleanup(self.db.close)

    def lead(self, source="GitHub", url=ISSUE, excerpt="Cannot save", day=DAY):
        self.db.execute("INSERT INTO leads VALUES (?,?,?,?,?,?,?,?)",
                        (url, source, day + "T17:30:00Z", "How to export?", excerpt, "open", day, day))
        self.db.commit()

    def test_upgrade_and_repeat_import_preserve_legacy_tables(self):
        legacy = sqlite3.connect(":memory:")
        self.addCleanup(legacy.close)
        legacy.executescript("""
            CREATE TABLE leads (url TEXT, source TEXT, published TEXT, title TEXT, excerpt TEXT);
            INSERT INTO leads VALUES ('https://news.ycombinator.com/item?id=1',
                                      'Hacker News','2026-10-10','title','excerpt');
            CREATE TABLE runs (id INTEGER PRIMARY KEY, detail TEXT);
            INSERT INTO runs VALUES (4,'existing');
        """)
        store.migrate(legacy)
        self.assertEqual(store.sync(legacy, {}, {}), 1)
        store.migrate(legacy)
        self.assertEqual(store.sync(legacy, {}, {}), 0)
        self.assertEqual(tuple(legacy.execute("SELECT * FROM runs").fetchone()), (4, "existing"))
        self.assertEqual(legacy.execute("SELECT excerpt FROM leads").fetchone()[0], "excerpt")
        self.assertEqual(legacy.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(store.counts(legacy), dict(total=1, pending=1, watch=0, research=0,
                                                   ignored=0, ready=0, failed=0))

    def test_public_allowlist_and_local_only_material(self):
        self.lead()
        self.lead("Product Hunt", "https://www.producthunt.com/posts/demo")
        self.lead("Hacker News", "https://news.ycombinator.com/item?id=2")
        self.lead("Reddit", "https://www.reddit.com/r/example/comments/new")
        self.lead("GitHub", "https://github.com.example.org/demo")
        self.lead("GitHub", ISSUE + "2", "Contact demo@example.test")
        marker = "not-for-indexing"
        ledger = dict(
            needs=[dict(url=ISSUE, source="GitHub", topic="导出", date=DAY, note="事实", pay="未核实付费")],
            products=[dict(name="产品", recorded=DAY, url="https://demo.test", price="$20",
                           review="https://demo.test/reviews", complaint="慢")],
            weekly=[marker], ideas=[marker], tracking=[marker])
        discovery = dict(
            repos=[dict(REPO, sample=marker, owner=marker), dict(REPO, id=9, private=True),
                   dict(REPO, id=11, name="example/hidden", intro="内容已隐藏，点击查看原文")],
            income=[dict(name="收入", amount="$50", recorded=DAY, test=marker,
                         urls=["https://case.test", "https://case.test/post"])])
        self.assertEqual(store.sync(self.db, ledger, discovery), 11)
        eligible = store.claim_candidates(self.db, 30)
        self.assertEqual({(i["source"], i["kind"]) for i in eligible},
                         {("Product Hunt", "产品发布"), ("Hacker News", "公开讨论"),
                          ("GitHub", "GitHub 议题"), ("GitHub", "开源仓库")})
        self.assertEqual(len(eligible), 4)
        self.assertEqual(store.list_items(self.db, q=marker)["total"], 0)
        self.assertEqual(store.list_items(self.db, q="https://case.test/post")["total"], 1)
        self.assertEqual(store.list_items(self.db, q="https://demo.test/reviews")["total"], 1)
        local = store.list_items(self.db, ai="excluded")
        self.assertEqual(local["total"], 7)
        for item in local["items"]:
            with self.assertRaises(ValueError):
                store.save_analysis(self.db, item["id"], "fake", "v1", ANALYSIS)

    def test_revisions_keep_decisions_separate_from_analysis(self):
        self.assertEqual(store.sync(self.db, {}, {"repos": [REPO]}), 1)
        item_id = store.claim_candidates(self.db, 1)[0]["id"]
        store.review(self.db, item_id, "codex", "research", "先验证")
        self.assertEqual(store.list_items(self.db, unreviewed_by="codex")["total"], 0)
        self.assertEqual(store.list_items(self.db, unreviewed_by="user")["total"], 1)
        self.assertEqual(store.counts(self.db)["pending"], 1)
        store.review(self.db, item_id, "user", "ignored", "先搁置")
        current = store.review(self.db, item_id, "user", "watch", "继续追踪")
        self.assertEqual(current["reviews"]["codex"]["note"], "先验证")
        self.assertEqual(current["reviews"]["user"]["stage"], "watch")
        self.assertEqual(store.counts(self.db)["watch"], 1)
        store.save_analysis(self.db, item_id, "fake", "v1", ANALYSIS)
        tomorrow = dict(REPO, day="2026-10-11", stars=999, forks=500, sample={"activity": 50})
        self.assertEqual(store.sync(self.db, {}, {"repos": [tomorrow]}), 0)
        self.assertEqual(store.claim_candidates(self.db, 1), [])
        self.assertEqual(store.get_item(self.db, item_id)["analysis"], ANALYSIS)
        self.assertEqual(store.list_items(self.db, "watch", "GitHub", "命名", "ready")["total"], 1)
        self.assertEqual(store.sync(self.db, {}, {"repos": [dict(tomorrow, intro="New purpose")]}), 0)
        store.sync(self.db, {}, {})  # Falling out of the next sample must not delete the observation.
        updated = store.get_item(self.db, item_id)
        self.assertEqual(updated["reviews"], current["reviews"])
        self.assertEqual(store.list_items(self.db, unreviewed_by="codex")["total"], 1)
        self.assertEqual(updated["ai_status"], "pending")
        self.assertIsNone(updated["analysis"])
        self.assertEqual(updated["date"], "2026-10-11")
        self.assertEqual(store.claim_candidates(self.db, 1)[0]["id"], item_id)
        history = store.history(self.db, item_id)
        self.assertEqual([r["excerpt"] for r in history["evidence"]], ["New purpose", "Batch processing"])
        draft = history["analyses"][0]
        self.assertEqual((draft["revision"], draft["model"], draft["version"]), (1, "fake", "v1"))
        self.assertEqual(draft["result"], ANALYSIS)
        self.assertEqual([(r["stage"], r["revision"]) for r in history["reviews"]],
                         [("watch", 1), ("ignored", 1), ("research", 1)])
        self.assertFalse(self.db.in_transaction)

    def test_same_batch_dedup_uses_id_not_repository_name(self):
        initial = {"repos": [REPO, REPO]}
        self.assertEqual(store.sync(self.db, {}, initial), 1)
        item_id = store.claim_candidates(self.db, 1)[0]["id"]
        store.review(self.db, item_id, "user", "watch", "观察改名")
        renamed = dict(REPO, name="example/renamed", day="2026-10-15")
        batch = {"repos": [renamed, REPO, dict(REPO, id=12)]}
        # Retained stale data and a different project reusing the old name.
        self.assertEqual(store.sync(self.db, {}, batch), 1)
        batch["repos"].reverse()
        self.assertEqual(store.sync(self.db, {}, batch), 0)
        self.assertEqual(store.sync(self.db, {}, initial), 0)
        current = store.get_item(self.db, item_id)
        self.assertEqual(current["title"], "example/renamed")
        self.assertEqual(current["reviews"]["user"]["note"], "观察改名")
        self.assertEqual(store.counts(self.db)["total"], 2)
        self.assertEqual(len(store.history(self.db, item_id)["evidence"]), 2)
        other = store.list_items(self.db, q="example/tool")["items"][0]
        self.assertNotEqual(other["id"], item_id)
        self.assertEqual(other["reviews"], {})

    def test_stale_review_rejected_without_mutating_either_decision(self):
        store.sync(self.db, {}, {"repos": [REPO]})
        opened = store.list_items(self.db)["items"][0]
        item_id = opened["id"]
        self.assertEqual(opened["revision"], 1)
        for reviewer in ("codex", "user"):
            store.review(self.db, item_id, reviewer, "watch", "初次判断", opened["revision"])
        store.sync(self.db, {}, {"repos": [dict(REPO, intro="Changed description")]})
        before = store.history(self.db, item_id)
        for reviewer in ("codex", "user"):
            with self.assertRaises(store.RevisionConflict):
                store.review(self.db, item_id, reviewer, "ignored", "过期意见", opened["revision"])
        self.assertEqual(store.history(self.db, item_id), before)
        self.assertEqual(store.claim_candidates(self.db, 1)[0]["revision"], 2)
        updated = store.review(self.db, item_id, "user", "research", "重新核实", revision=2)
        self.assertEqual(updated["revision"], 2)
        self.assertEqual(updated["reviews"]["user"]["revision"], 2)
        self.assertEqual(updated["reviews"]["codex"]["revision"], 1)
        self.assertEqual(store.get_item(self.db, item_id), updated)
        self.assertFalse(self.db.in_transaction)

    def test_upgrade_older_view_preserves_evidence_and_existing_decisions(self):
        store.sync(self.db, {}, {"repos": [REPO]})
        item_id = store.claim_candidates(self.db, 1)[0]["id"]
        store.review(self.db, item_id, "codex", "watch", "初审")
        store.sync(self.db, {}, {"repos": [dict(REPO, intro="Change")]})
        store.save_analysis(self.db, item_id, "fake", "v1", ANALYSIS)
        current = store.review(self.db, item_id, "user", "research", "复核")
        before = store.history(self.db, item_id)
        self.db.executescript("""
            DROP VIEW observation_current;
            CREATE VIEW observation_current AS SELECT id,revision FROM observations;
        """)
        store.migrate(self.db)
        store.migrate(self.db)
        self.assertEqual(store.get_item(self.db, item_id), current)
        self.assertEqual(store.history(self.db, item_id), before)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_failure_backoff_recovery_and_pending_priority(self):
        self.lead()
        store.sync(self.db, {}, {})
        item_id = store.claim_candidates(self.db, 1)[0]["id"]
        now = datetime.now(UTC)
        with patch.object(store, "datetime") as clock:
            clock.now.return_value = now
            store.save_analysis(self.db, item_id, "fake", "v1", error="timeout")
            self.assertEqual(store.counts(self.db)["failed"], 1)
            clock.now.return_value = now + timedelta(hours=23)
            self.assertEqual(store.claim_candidates(self.db, 1), [])
            self.lead("GitHub", ISSUE + "3", day="2026-10-14")
            self.lead("GitHub", ISSUE + "4", day="2026-10-13")
            store.sync(self.db, {}, {})
            clock.now.return_value = now + timedelta(hours=24)
            self.assertEqual(store.claim_candidates(self.db, 1)[0]["url"], ISSUE + "3")
            self.assertEqual([i["url"] for i in store.claim_candidates(self.db, 2)], [ISSUE + "3", ISSUE])
            store.save_analysis(self.db, item_id, "fake", "v2", ANALYSIS)
            store.save_analysis(self.db, item_id, "fake", "v2", error="timeout")
        self.assertEqual(store.counts(self.db)["ready"], 1)
        self.assertEqual(store.counts(self.db)["failed"], 0)
        attempts = store.history(self.db, item_id)["analyses"]
        self.assertEqual([a["error"] for a in attempts], [None, "timeout"])

    def test_filters_pagination_and_local_dates(self):
        self.lead(excerpt="Saving failed at 95%")
        self.lead("Hacker News", "https://news.ycombinator.com/item?id=1", day="2026-10-14")
        store.sync(self.db, {}, {})
        first = store.list_items(self.db, size=1)
        self.assertEqual(first["total"], 2)
        self.assertEqual(first["items"][0]["date"], "2026-10-15")
        self.assertEqual(store.list_items(self.db, page=2, size=1)["items"][0]["url"], ISSUE)
        self.assertEqual(store.list_items(self.db, page=3, size=1)["items"], [])
        filtered = store.list_items(self.db, source="GitHub", q="FAILED")
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["sources"], ["GitHub", "Hacker News"])
        self.assertEqual(store.list_items(self.db, q="%")["total"], 1)
        self.assertEqual(store.list_items(self.db, q="' OR 1=1 --")["total"], 0)

    def test_invalid_import_rolls_back_all_observations(self):
        self.lead()
        with self.assertRaises(ValueError):
            store.sync(self.db, dict(needs=[dict(url="javascript:bad")]), {})
        self.assertEqual(store.counts(self.db)["total"], 0)
        self.assertEqual(store.sync(self.db, {}, {}), 1)

    def test_rejects_bad_requests_without_mutation(self):
        self.assertIsNone(store.get_item(self.db, 123))
        with self.assertRaises(LookupError):
            store.history(self.db, 123)
        with self.assertRaises(LookupError):
            store.review(self.db, 123, "codex", "watch", "")
        with self.assertRaises(LookupError):
            store.review(self.db, 123, "codex", "watch", "", 1)
        for revision in (True, 0, -1, "1", 1.0):
            with self.assertRaises(ValueError):
                store.review(self.db, 123, "user", "watch", "", revision)
        with self.assertRaises(LookupError):
            store.save_analysis(self.db, 123, "fake", "v1", ANALYSIS)
        for filters in (dict(page=0), dict(size=-1), dict(size=True), dict(q=None),
                        dict(stage="ready"), dict(ai="watch")):
            with self.assertRaises(ValueError):
                store.list_items(self.db, **filters)
        for fields in (("bot", "watch", ""), ("user", "send", ""), ("user", "watch", "x" * 2001)):
            with self.assertRaises(ValueError):
                store.review(self.db, 123, *fields)
        for result in (dict(error="unsafe text!"), dict(result={}), dict(result=ANALYSIS, error="error"),
                       dict(result=dict(ANALYSIS, tags="bad")), dict(result=dict(ANALYSIS, score=10))):
            with self.assertRaises(ValueError):
                store.save_analysis(self.db, 123, "fake", "v1", **result)
        self.assertEqual(store.counts(self.db)["total"], 0)
