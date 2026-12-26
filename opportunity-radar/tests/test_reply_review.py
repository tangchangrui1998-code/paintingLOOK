"""Synthetic daily scans and browser fallbacks. No network, browser profile or real data."""
from datetime import datetime, timedelta
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend import reply_review, watches
from backend.common import TZ
from backend.web import api

POST = "https://www.reddit.com/r/test/comments/post1/"
URL = POST + "comment/longid1234567/"
SECOND = POST + "comment/second/"
TIME = "2026-12-25T15:04:00Z"
DETAIL = dict(url=URL, kind="direct", summary="先固定选片，再核实时长。", impact="已有脚本", draft="How many frames?",
              posted_at=TIME)


class DailyReview(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        offline = patch("socket.socket.connect", side_effect=AssertionError("unexpected network"))
        self.addCleanup(offline.stop)
        offline.start()
        day = datetime.now(TZ).date()
        self.today = day.isoformat()
        self.until = (day + timedelta(days=7)).isoformat()
        watches.change(self.root, dict(action="add_post", topic="test", domain="视频与剪辑",
                                       url=POST, day=self.today, until=self.until))
        self.path = self.root / "data/reelpreflight-watch-001.json"

    def scan(self, status, *metadata):
        with patch.object(watches.reddit_replies, "fetch_replies",
                          return_value=dict(status=status, replies=list(metadata))) as request:
            result = reply_review.scan(self.root)
        request.assert_called_once_with(POST)
        self.assertEqual(result["failed_ids"], [])
        return result["threads"][0]

    def save(self, *items, **changes):
        review = dict(target=POST, status="partial", replies=list(items))
        review.update(changes)
        return reply_review.save(self.root, "001", review)

    def test_restricted_api_partial_fallback_readback_and_repeat(self):
        first = self.scan("unavailable")
        self.assertEqual(first["status"], "unavailable")
        self.assertTrue(first["needs_browser"])
        saved = self.save(DETAIL, status="ok", visible=1, total=2)
        self.assertEqual((saved["added"], saved["status"], saved["verified"]), (1, "partial", [URL]))
        code, data = api.get(self.root, "/api/replies")
        self.assertEqual(code, 200)
        only, = data["threads"][0]["replies"]
        self.assertTrue(only["unread"])
        self.assertEqual(only["posted_at"], "2026-12-25T23:04:00+08:00")
        self.assertEqual(data["unread_keys"], [only["key"]])
        watches.change(self.root, dict(action="read", id="001", keys=data["unread_keys"]))
        self.assertEqual(self.save(DETAIL)["added"], 0)
        self.assertFalse(api.get(self.root, "/api/replies/summary")[1]["unread_keys"])
        report = reply_review.report(self.root)["threads"][0]
        self.assertEqual(report["known"], [URL])
        self.assertEqual(report["new"][0]["summary"], DETAIL["summary"])
        self.assertTrue(report["needs_browser"])

    def test_scan_metadata_then_browser_enrichment_is_not_second_arrival(self):
        row = self.scan("ok", dict(url=URL, kind="direct", posted_at=TIME))
        self.assertEqual(row["pending_summary"], [URL])
        self.assertTrue(row["needs_browser"])
        saved = self.save(DETAIL, status="ok", total=1, visible=1)
        self.assertEqual(saved["added"], 0)
        self.assertEqual(saved["pending_summary"], [])
        report = reply_review.report(self.root)["threads"][0]
        self.assertFalse(report["needs_browser"])
        self.assertEqual(report["new"][0]["impact"], DETAIL["impact"])
        self.assertEqual(len(watches.inbox(self.root)["unread_keys"]), 1)

    def test_locked_post_can_finish_summaries_but_never_reopens(self):
        row = self.scan("locked", dict(url=URL, kind="direct"))
        self.assertTrue(row["needs_browser"])
        self.assertEqual(self.save(DETAIL)["status"], "locked")
        self.assertFalse(watches.inbox(self.root)["threads"][0]["active"])
        self.assertFalse(reply_review.report(self.root)["threads"][0]["needs_browser"])
        with self.assertRaises(ValueError):
            self.save(dict(DETAIL, url=SECOND))

    def test_unchecked_empty_verified_empty_and_cooldown(self):
        t = reply_review.report(self.root)["threads"][0]
        self.assertEqual(t["status"], "unchecked")
        self.assertTrue(t["needs_browser"])
        row = self.scan("ok")
        self.assertFalse(row["needs_browser"])
        self.assertEqual(row["known"], [])
        with patch.object(watches.reddit_replies, "fetch_replies") as request:
            self.assertEqual(reply_review.scan(self.root)["threads"][0], row)
        request.assert_not_called()

    def test_reject_partial_proof_of_completeness_and_unsafe_inputs(self):
        before = self.path.read_bytes()
        for review in [dict(target="https://example.org/"), dict(replies=[dict(DETAIL, url=SECOND.replace("post1","other"))]),
                       dict(replies=[dict(DETAIL, parent_url=SECOND)]), dict(replies=[dict(DETAIL, kind="nested")]),
                       dict(replies=[dict(DETAIL, kind="nested", parent_url=URL)]),
                       dict(replies=[DETAIL, DETAIL]), dict(replies=[dict(DETAIL, summary="")]),
                       dict(status="unavailable")]:
            with self.assertRaises(ValueError):
                self.save(DETAIL, **review)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.save(status="ok")["status"], "partial")
        self.assertEqual(self.save(status="ok", visible=0, total=0)["status"], "ok")

    def test_comment_watch_excludes_other_branches_and_mine(self):
        watches.change(self.root, dict(action="pause", id="001", paused=True))
        target = URL.replace("post1", "post2")
        external = SECOND.replace("post1", "post2")
        watches.change(self.root, dict(action="add", topic="root", url=target, day=self.today, until=self.until))
        for url, parent in [(external, URL), (target, target), (external, external)]:
            with self.assertRaises(ValueError):
                reply_review.save(self.root, "002", dict(target=target, status="ok",
                                  replies=[dict(DETAIL, url=url, parent_url=parent)]))
        saved = reply_review.save(self.root, "002", dict(target=target, status="ok",
                                  replies=[dict(DETAIL, url=external, parent_url=target)]))
        self.assertEqual(saved["verified"], [external])
        self.assertEqual([row["id"] for row in reply_review.report(self.root)["threads"]], ["002"])

    def test_invalid_files_and_save_failures_are_not_reported_as_success(self):
        other = self.path.with_name("reelpreflight-watch-002.json")
        other.write_text("bad-private-file")
        with patch.object(watches, "check", side_effect=OSError("private error")):
            result = reply_review.scan(self.root)
        self.assertEqual(result["failed_ids"], ["001"])
        self.assertEqual(result["invalid"], 1)
        self.assertNotIn("private", json.dumps(result))
        self.assertEqual(other.read_text(), "bad-private-file")
        with patch.object(watches, "record", return_value=1), self.assertRaises(ValueError):
            self.save(DETAIL)

    def test_failed_rerun_does_not_reuse_success_from_this_morning(self):
        self.scan("ok")
        with patch.object(watches, "check", side_effect=OSError):
            result = reply_review.scan(self.root)
        self.assertEqual(result["failed_ids"], ["001"])
        row, = result["threads"]
        self.assertEqual((row["status"], row["checked_at"], row["needs_browser"]), ("unchecked", "", True))
        self.assertEqual(self.save(DETAIL, status="ok", visible=1, total=1)["status"], "ok")
        self.assertEqual(self.save(status="ok", visible=0, total=0)["status"], "partial")

    def test_comment_requires_connected_branch_even_for_unordered_nested_replies(self):
        target = URL.replace("post1", "post2")
        first = SECOND.replace("post1", "post2")
        child = first.replace("second", "third")
        sibling = first.replace("second", "fourth")
        watches.change(self.root, dict(action="add", topic="root", url=target, day=self.today, until=self.until))

        def save(*replies):
            return reply_review.save(self.root, "002", dict(target=target, status="ok", replies=list(replies)))

        direct = dict(DETAIL, url=first, parent_url=target)
        nested = dict(DETAIL, url=child, kind="nested", parent_url=first)
        for parent in (sibling, target, child):
            with self.assertRaises(ValueError):
                save(direct, dict(nested, parent_url=parent))
        with self.assertRaises(ValueError):
            save(nested, dict(nested, url=first, parent_url=child))
        self.assertEqual(save(nested, direct)["added"], 2)
        watches.change(self.root, dict(action="continue", id="002", url=sibling, day=self.today, note=""))
        with self.assertRaises(ValueError):
            save(dict(nested, url=sibling))
        self.assertEqual(save(dict(nested, url=first.replace("second", "fifth"), parent_url=sibling))["added"], 1)

    def test_post_allows_external_response_to_the_submitter_but_checks_visible_count(self):
        nested = dict(DETAIL, kind="nested", parent_url=SECOND)
        self.assertEqual(self.save(nested, status="ok", total=1, visible=1)["status"], "partial")
        self.assertEqual(self.save(nested, status="ok", total=2, visible=2)["status"], "ok")
        self.assertEqual(reply_review.report(self.root)["threads"][0]["known"], [URL])

    def test_cli_summary_reads_only_persisted_data(self):
        output = StringIO()
        with patch.object(reply_review, "ROOT", self.root), patch("sys.stdout", output), \
             patch("sys.argv", ["review", "save", "001"]), patch("sys.stdin", StringIO(json.dumps(dict(
                 target=POST, status="partial", replies=[dict(DETAIL, body="private-body", author="private-handle")])))):
            reply_review.main()
        self.assertEqual(json.loads(output.getvalue())["added"], 1)
        raw = self.path.read_bytes()
        output = StringIO()
        with patch.object(reply_review, "ROOT", self.root), patch("sys.stdout", output), \
             patch("sys.argv", ["review", "report"]):
            reply_review.main()
        self.assertEqual(raw, self.path.read_bytes())
        self.assertNotIn(b"private-", raw)
        self.assertNotIn("private-", output.getvalue())
        self.assertEqual(json.loads(output.getvalue())["threads"][0]["new"][0]["url"], URL)
