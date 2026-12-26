"""The list and inference queue mix evidence kinds after applying filters."""
from collections import Counter
import unittest

from backend import database, store


DAY = "2026-12-24"
ISSUE, COMMENT, LAUNCH, REPO = "GitHub 议题", "公开讨论", "产品发布", "开源仓库"


class QueueBalanceTests(unittest.TestCase):
    def setUp(self):
        self.db = database.connect(":memory:")
        self.addCleanup(self.db.close)

    def seed(self, *, issues=0, comments=0, launches=0, repos=0, lead_day=DAY):
        feeds = (
            ("GitHub", "https://github.com/demo/test/issues/", issues),
            ("Hacker News", "https://news.ycombinator.com/item?id=", comments),
            ("Product Hunt", "https://www.producthunt.com/posts/", launches),
        )
        for source, prefix, count in feeds:
            for number in range(1, count + 1):
                self.db.execute("INSERT INTO leads VALUES (?,?,?,?,?,?,?,?)", (
                    prefix + str(number), source, lead_day, f"Video export {number}",
                    "Missing output", "", lead_day, lead_day))
        samples = [dict(id=i, name=f"demo/r{i}", intro="Video export", day=DAY)
                   for i in range(1, repos + 1)]
        store.sync(self.db, {}, {"repos": samples})

    def test_same_day_mixed_before_pagination(self):
        self.seed(issues=19, comments=45, launches=5, repos=50)
        page = store.list_items(self.db)
        self.assertEqual(page["total"], 119)
        self.assertEqual(Counter(r["kind"] for r in page["items"]),
                         {ISSUE: 10, COMMENT: 10, LAUNCH: 5, REPO: 5})
        ids = [r["id"] for i in range(1, 19)
               for r in store.list_items(self.db, size=7, page=i)["items"]]
        self.assertEqual(len(ids), 119)
        self.assertEqual(len(set(ids)), 119)
        self.assertEqual(ids[:30], [r["id"] for r in page["items"]])
        batch = store.claim_candidates(self.db, 50)
        self.assertEqual(len(batch), 50)
        self.assertEqual({r["kind"] for r in batch}, {ISSUE, COMMENT, LAUNCH, REPO})
        self.assertLessEqual(sum(r["kind"] == REPO for r in batch), 10)

    def test_filters_applied_before_rotation_and_budget(self):
        self.seed(issues=8, comments=8, repos=12)
        # A single GitHub filter still mixes issues and repository samples.
        github = store.list_items(self.db, source="GitHub", size=3)
        self.assertEqual([r["kind"] for r in github["items"]], [ISSUE, ISSUE, REPO])
        for item in store.list_items(self.db)["items"]:
            if item["kind"] != COMMENT and item["id"] % 2:
                store.set_domain(self.db, item["id"], "音频与语音", 1)
        audio = store.list_items(self.db, domain="音频与语音", size=3)
        self.assertEqual(audio["total"], 10)
        self.assertEqual([r["kind"] for r in audio["items"]], [ISSUE, ISSUE, REPO])
        batch = store.claim_candidates(self.db, 5, domain="音频与语音")
        self.assertEqual(Counter(r["kind"] for r in batch), {ISSUE: 4, REPO: 1})
        self.assertTrue(all(r["id"] % 2 for r in batch))

    def test_newer_day_first_but_repo_overflow_waits_for_older_pending(self):
        self.seed(issues=10, repos=12, lead_day="2026-12-23")
        self.assertEqual(store.list_items(self.db, size=1)["items"][0]["kind"], REPO)
        self.assertEqual(store.claim_candidates(self.db, 1)[0]["kind"], ISSUE)
        batch = store.claim_candidates(self.db, 10)
        self.assertEqual(Counter(r["kind"] for r in batch), {ISSUE: 8, REPO: 2})
        self.assertEqual([r["id"] for r in batch[:2]], [22, 21])
        # Soft quota can be exceeded to fill the requested limit.
        large = store.claim_candidates(self.db, 20)
        self.assertEqual(Counter(r["kind"] for r in large), {ISSUE: 10, REPO: 10})
        self.assertEqual(len({r["id"] for r in large}), 20)

    def test_retry_slot_survives_balancing_and_respects_backoff(self):
        self.seed(issues=8, comments=8, repos=20)
        first, second = store.claim_candidates(self.db, 2)
        for item in (first, second):
            store.save_analysis(self.db, item["id"], "mock", "v1", error="timeout")
        self.db.execute("UPDATE observation_analyses SET created_at='2020-01-01T00:00:00Z' "
                        "WHERE item_id=?", (first["id"],))
        batch = store.claim_candidates(self.db, 10)
        self.assertEqual(len(batch), 10)
        self.assertEqual(batch[-1]["id"], first["id"])
        self.assertNotIn(second["id"], [r["id"] for r in batch])
        self.assertTrue(all(r["ai_status"] == "pending" for r in batch[:-1]))
