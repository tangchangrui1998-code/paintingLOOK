"""No live HTTP requests. Exercise query budgets, filtering and partial receipts."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from backend import database
from backend.collectors import feeds, scout, sources
from backend.collectors.domain_queries import SAMPLES, issue_domain
from backend.store.categories import TOPICS


NOW = datetime(2026, 12, 23, 7, tzinfo=timezone.utc)
SINCE = NOW - timedelta(days=7)
PUBLISHED = "2026-12-20T12:00:00Z"


def issue_page(*rows):
    return dict(items=list(rows), total_count=len(rows), incomplete_results=False)


def issue(repo, number, title, body=""):
    return dict(html_url=f"https://github.com/{repo}/issues/{number}", created_at=PUBLISHED,
                state="open", title=title, body=body)


def params(url):
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


class DomainSourcesTest(unittest.TestCase):
    def test_video_only_queries_and_competitor_filter(self):
        domain = "视频与剪辑"
        feed = b'<feed><entry><title>Video clips</title><link href="https://example.org/v"/></entry><entry><title>PDF</title></entry></feed>'
        with patch.object(sources, "fetch", side_effect=[issue_page(), *[dict(hits=[])]*3, feed]) as fetch:
            _, detail = sources.github(SINCE, domain)
            self.assertIn("视频与剪辑 · 1 组", detail)
            sources.hn(SINCE, domain)
            rows, _ = sources.producthunt(SINCE, domain)
        queries = [params(call.args[0]) for call in fetch.call_args_list]
        self.assertEqual(len(queries), 5)
        self.assertIn("Comfy-Org/ComfyUI", queries[0]["q"])
        self.assertEqual([q["query"] for q in queries[1:4]], list(SAMPLES[0].comments))
        self.assertEqual([row[2] for row in rows], ["Video clips"])

    def test_video_scout_filters_before_ranking_and_accepts_zero_results(self):
        for pool in scout.POOLS:
            def get(url):
                query = params(url)
                self.assertIn("video OR ComfyUI OR ffmpeg in:name,description", query["q"])
                self.assertEqual(query["sort"], pool[2])
                return issue_page()
            self.assertEqual(scout.search(pool, NOW.date(), get, "视频与剪辑"), [])
            with self.assertRaises(ValueError):
                scout.search(pool, NOW.date(), lambda _: dict(issue_page(), incomplete_results=True), "视频与剪辑")

    def test_issue_budget_and_source_domain(self):
        self.assertEqual([s.domain for s in SAMPLES], list(TOPICS))
        self.assertLessEqual(len(SAMPLES) + len(scout.POOLS), 10)
        pages = []
        for sample in SAMPLES:
            row = issue(sample.repos[0], 10, "Unable to export")
            pages.append(issue_page(row, dict(row, pull_request={}), dict(row, user={"type":"Bot"})))
        with patch.object(sources, "fetch", side_effect=pages) as fetch:
            rows, detail = sources.github(SINCE)
        self.assertEqual(fetch.call_count, 7)
        self.assertEqual([issue_domain(row[0]) for row in rows], list(TOPICS))
        self.assertEqual(issue_domain("https://github.com/foo/bar/issues/2"), "")
        self.assertEqual(issue_domain("https://github.com/mozilla/pdf.js/pull/1"), "")
        self.assertNotIn("截断", detail)
        for call, sample in zip(fetch.call_args_list, SAMPLES):
            query = params(call.args[0])
            self.assertEqual(int(query["per_page"]), sample.limit)
            self.assertIn("created:>=2026-12-16", query["q"])
            self.assertIn(f"{sample.issue} in:title,body", query["q"])
            for repo in sample.repos:
                self.assertIn("repo:" + repo, query["q"])

    def test_hn_limits_duplicates_and_non_matching_comments(self):
        pages = []
        keyword_list = [q for sample in SAMPLES for q in sample.comments]
        for i, term in enumerate(keyword_list):
            comment = dict(objectID=max(i, 2), created_at=PUBLISHED, comment_text=f"Trying {term} export.")
            pages.append(dict(hits=[comment, dict(comment, comment_text="unrelated")], nbHits=160))
        with patch.object(sources, "fetch", side_effect=pages) as fetch:
            rows, detail = sources.hn(SINCE)
        queries = [params(call.args[0]) for call in fetch.call_args_list]
        self.assertEqual([q["query"] for q in queries[:3]], ["AI video", "ComfyUI", "video generation"])
        self.assertEqual([int(q["hitsPerPage"]) for q in queries], [100]*3 + [25]*6)
        self.assertTrue(all(q["numericFilters"] == f"created_at_i>{int(SINCE.timestamp())}" for q in queries))
        self.assertIn("截断", detail)
        self.assertEqual(len(rows), 7)

    def test_producthunt_one_feed_multiple_domains(self):
        words = ["storyboards", "audio", "image", "workflow", "spreadsheet", "docker", "billing"]
        entries = [f'<entry><title>{word}</title><link href="https://example.org/{word}" />'
                   f'<published>{PUBLISHED}</published></entry>' for word in words + ["unrelated"]]
        with patch.object(sources, "fetch", return_value=("<feed>"+"".join(entries)+"</feed>").encode()) as get:
            rows, _ = sources.producthunt(SINCE)
        self.assertEqual(get.call_count, 1)
        self.assertEqual([r[2] for r in rows], words)

    def test_limits_redaction_and_logs(self):
        batch = [issue("openai/whisper", i, "Audio",
                       "<!--template-->Sound cuts out\n### Logs\nexcluded") for i in range(30)]
        batch[1]["body"] = "Please check /Users/demo/config"
        batch[2]["body"] = "Contact demo@example.org"
        batch[3]["title"] = "token=fake"
        with patch.object(sources, "fetch", side_effect=[issue_page(), issue_page(*batch)] + [issue_page()]*5):
            rows, detail = sources.github(SINCE)
        self.assertEqual(len(rows), 25)
        self.assertEqual(rows[0][3], "Sound cuts out")
        self.assertNotIn("demo", str(rows))
        self.assertNotIn("fake", str(rows))
        self.assertNotIn("excluded", str(rows))
        self.assertIn("截断", detail)

    def test_partial_search_stops_and_commits_successes(self):
        db = database.connect(":memory:")
        self.addCleanup(db.close)
        first = issue_page(issue("Comfy-Org/ComfyUI", 10, "Video issue"))
        error = HTTPError("https://example.org", 429, "private failure details", None, None)
        with patch.object(feeds, "SOURCES", {"GitHub": sources.github}), \
                patch.object(sources, "fetch", side_effect=[first, error]) as get, \
                redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            self.assertEqual(feeds.collect(db, NOW, 7), 1)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(db.execute("SELECT count(*) FROM leads").fetchone()[0], 1)
        status = db.execute("SELECT * FROM runs").fetchone()
        self.assertEqual((status["ok"],status["added"]), (0,1))
        self.assertIn("HTTP 429", status["detail"])
        self.assertIn("1/7", status["detail"])
        self.assertNotIn("private", status["detail"])

    def test_timeout_before_first_page(self):
        with patch.object(sources, "fetch", side_effect=TimeoutError) as get:
            with self.assertRaises(sources.PartialFeed) as ctx:
                sources.hn(SINCE)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(ctx.exception.rows, [])
        self.assertIn("TimeoutError", str(ctx.exception))
