"""Opt-in forum feeds through real jobs, scoped receipts and disposable SQLite."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from email.message import Message
from email.utils import format_datetime
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import call, patch
from urllib.error import HTTPError
from urllib.parse import urlencode

from backend import ai, collection, config, database, pipeline
from backend.collectors import feeds, forums, sources
from backend.common import UTC
from backend.web import api


SETTINGS = "/api/settings/collection"
VIDEO = "视频与剪辑"
AUDIO = "音频与语音"
SHOTCUT = "https://forum.shotcut.org/latest.rss"
AUDACITY = "https://forum.audacityteam.org/latest.rss"


def feed(url, published, slug="export-help"):
    base = url.rsplit("/", 1)[0]
    category = "Help/How To" if url == SHOTCUT else "Windows"
    return f"""<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/">
    <channel><title>Forum</title><link>{base}/</link>
    <item><title>How can I export several tracks at once?</title>
      <category>{category}</category><dc:creator>PRIVATE_HANDLE</dc:creator>
      <description><![CDATA[<p>Batch export fails.</p>]]></description>
      <link>{base}/t/{slug}/123</link><pubDate>{format_datetime(published)}</pubDate>
    </item></channel></rss>""".encode()


class ForumPipelineTest(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        (self.root / "dashboard.html.in").write_text("<html>__DATA__</html>")
        database.initialize(self.root)
        self.output = StringIO()
        self.published = datetime.now(UTC) - timedelta(hours=1)
        self.fetch = stack.enter_context(patch.object(forums, "fetch",
                                                     side_effect=lambda url: feed(url, self.published)))
        self.old = stack.enter_context(patch.object(sources, "fetch", side_effect=AssertionError("unexpected feed")))
        self.scout = stack.enter_context(patch.object(feeds, "refresh_scout",
                                                     return_value=dict(sampled=0, checked=0, problems=[])))
        provider = config.Provider("custom", "mock", "https://example.invalid", "fixture")
        stack.enter_context(patch.object(config, "load_provider", return_value=provider))
        self.model = stack.enter_context(patch.object(ai, "analyze", side_effect=AssertionError("unexpected model")))

    def get(self, path):
        code, body = api.get(self.root, path)
        self.assertEqual(code, 200, body)
        return body

    def save(self, *names, domain="all", status=200):
        raw = json.dumps(dict(collection.defaults(), domain=domain, sources=names)).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(raw))
        code, body = api.post(SimpleNamespace(path=SETTINGS, headers=headers, rfile=BytesIO(raw)), self.root)
        self.assertEqual(code, status, body)
        if status == 200:
            self.assertEqual(body, self.get(SETTINGS))
        return body

    def collect(self, domain=None):
        with redirect_stdout(self.output), redirect_stderr(self.output):
            return pipeline.execute("collect", self.root, domain=domain)

    def test_default_and_legacy_installations_keep_only_the_original_sources(self):
        original = ["GitHub", "Hacker News", "Product Hunt"]
        options = self.get(SETTINGS)
        self.assertEqual(options["sources"], original)
        self.assertEqual(len(options["forums"]), 7)
        self.assertCountEqual(options["available"], original + [item["source"] for item in options["forums"]])
        self.assertIn(dict(source="Shotcut", domain=VIDEO, url=SHOTCUT), options["forums"])
        self.assertIn(dict(source="Audacity", domain=AUDIO, url=AUDACITY), options["forums"])
        self.assertEqual(self.get("/api/runs")["coverage"]["forums"], options["forums"])

        def legacy(url, as_json=True):
            if not as_json:
                return b"<feed><entry/></feed>"
            if url.startswith("https://api.github.com/"):
                return dict(items=[], total_count=0, incomplete_results=False)
            return dict(hits=[])

        self.old.side_effect = legacy
        self.assertEqual(self.collect(VIDEO)["status"], "ok")
        (self.root / collection.PATH).write_text(json.dumps(dict(domain=AUDIO)))
        self.assertEqual(self.get(SETTINGS)["sources"], original)
        self.assertEqual(self.collect()["status"], "ok")
        self.fetch.assert_not_called()
        self.assertCountEqual(self.get("/api/runs")["coverage"]["scopes"]["latest"], original)

    def test_manual_scope_cannot_broaden_or_replace_the_saved_range(self):
        saved = self.save("Shotcut", "Audacity", domain=VIDEO)
        self.assertEqual(self.get("/api/status")["collect_domains"], ["all", VIDEO, AUDIO])
        self.save("Audacity", domain=VIDEO, status=400)
        with self.assertRaises(ValueError):
            self.collect("运营与商业")
        self.assertFalse(self.get("/api/runs")["items"])
        self.fetch.assert_not_called()
        self.assertEqual(self.collect(AUDIO)["status"], "ok")
        self.fetch.assert_called_once_with(AUDACITY)
        self.assertEqual(self.collect()["status"], "ok")
        self.assertEqual(self.fetch.call_args_list, [call(AUDACITY), call(SHOTCUT)])
        self.assertEqual(self.get(SETTINGS), saved)
        scopes = self.get("/api/runs")["coverage"]["scopes"]
        self.assertEqual(list(scopes[VIDEO]), ["Shotcut"])
        self.assertEqual(list(scopes[AUDIO]), ["Audacity"])
        self.assertEqual(self.get("/api/observations")["total"], 2)
        self.model.assert_not_called()
        self.old.assert_not_called()
        self.scout.assert_not_called()

    def test_global_receipts_and_workspace_are_projected_onto_the_matching_forum_domain(self):
        saved = self.save("Shotcut", "Audacity")
        self.assertEqual(self.collect()["added"], 2)
        scopes = self.get("/api/runs")["coverage"]["scopes"]
        self.assertNotIn("forum_sources", self.get("/api/workspace"))
        for domain, names in (("all", ["Shotcut", "Audacity"]), (VIDEO, ["Shotcut"]), (AUDIO, ["Audacity"]),
                              ("运营与商业", [])):
            with self.subTest(domain=domain):
                page = self.get("/api/workspace?" + urlencode(dict(domain=domain)))
                self.assertEqual(page["forum_sources"], [row["source"] for row in saved["forums"]])
                self.assertCountEqual((row["source"] for row in page["leads"]), names)
                self.assertCountEqual((row["source"] for row in page["sources"]), names)
                self.assertCountEqual(scopes[domain], names)

    def test_renamed_topic_and_disabled_source_keep_one_local_record(self):
        self.save("Shotcut")
        self.assertEqual(self.collect()["added"], 1)
        self.fetch.side_effect = None
        self.fetch.return_value = feed(SHOTCUT, self.published, "renamed-thread")
        self.assertEqual(self.collect()["added"], 0)
        item, = self.get("/api/observations?source=Shotcut")["items"]
        self.assertEqual(item["url"], "https://forum.shotcut.org/t/123")
        self.assertEqual((item["revision"], item["domain"], item["ai_status"]), (1, VIDEO, "excluded"))
        self.assertNotIn("PRIVATE_HANDLE", (self.root / "reports/index.html").read_text())
        self.fetch.reset_mock()
        self.fetch.side_effect = lambda url: feed(url, self.published)
        self.save("Audacity")
        self.assertEqual(self.collect()["added"], 1)
        self.fetch.assert_called_once_with(AUDACITY)
        self.assertEqual(self.get("/api/observations?source=Shotcut")["items"], [item])
        health = self.get("/api/runs")["coverage"]
        self.assertEqual(health["enabled"], ["Audacity"])
        self.assertEqual(self.get("/api/status")["collect_domains"], ["all", AUDIO])
        self.assertEqual(health["scopes"]["latest"]["Shotcut"]["added"], 0)
        self.model.assert_not_called()

    def test_invalid_feed_is_a_failed_attempt_and_can_recover(self):
        self.save("Shotcut", "Audacity")
        self.fetch.side_effect = lambda url: (b"<html>PRIVATE_RESPONSE</html>" if url == SHOTCUT
                                              else feed(url, self.published))
        failed = self.collect()
        self.assertEqual((failed["status"], failed["failed"], failed["added"]), ("partial", ["Shotcut"], 1))
        latest = self.get("/api/runs")["coverage"]["scopes"]["latest"]
        self.assertFalse(latest["Shotcut"]["ok"])
        self.assertIsNone(latest["Shotcut"]["last_success"])
        self.assertEqual(latest["Audacity"]["added"], 1)
        self.assertNotIn("PRIVATE_RESPONSE", self.output.getvalue())
        self.fetch.side_effect = lambda url: feed(url, self.published)
        recovered = self.collect()
        self.assertEqual((recovered["status"], recovered["added"]), ("ok", 1))
        latest = self.get("/api/runs")["coverage"]["scopes"]["latest"]
        self.assertEqual(latest["Shotcut"]["last_success"], latest["Shotcut"]["started"])
        self.assertEqual(latest["Audacity"]["added"], 0)

    def test_rate_limit_is_private_and_does_not_block_the_other_forum(self):
        self.save("Shotcut", "Audacity")
        self.assertEqual(self.collect()["status"], "ok")
        first = self.get("/api/runs")["coverage"]["scopes"]["latest"]["Shotcut"]["started"]

        def limited(url):
            if url == SHOTCUT:
                raise HTTPError(url + "?token=PRIVATE_QUERY", 429, "PRIVATE_RESPONSE",
                                {"Retry-After": "600"}, BytesIO(b"PRIVATE_BODY"))
            return feed(url, self.published)

        self.fetch.reset_mock()
        self.fetch.side_effect = limited
        retry = []
        for failure in ("HTTP 429", "Cooldown"):
            result = self.collect()
            self.assertEqual((result["status"], result["failed"]), ("partial", ["Shotcut"]))
            history = self.get("/api/runs")
            latest = history["coverage"]["scopes"]["latest"]
            self.assertEqual(latest["Shotcut"]["failure"], failure)
            retry.append(datetime.fromisoformat(latest["Shotcut"]["retry_at"]))
            self.assertEqual(latest["Shotcut"]["last_success"], first)
            self.assertTrue(latest["Audacity"]["ok"])
            status = self.get("/api/status")
            self.assertFalse(status["running"])
            self.assertEqual(status["last_run"]["status"], "partial")
            self.assertNotIn("PRIVATE_", json.dumps([history, status, result]))
        self.assertEqual(retry[0], retry[1])
        self.assertGreater(retry[0], datetime.now(UTC))
        self.assertCountEqual(self.fetch.call_args_list, [call(SHOTCUT), call(AUDACITY), call(AUDACITY)])
        self.assertEqual(self.get("/api/observations")["total"], 2)
        self.assertNotIn("PRIVATE_", self.output.getvalue())
        self.assertNotIn("PRIVATE_", (self.root / "reports/index.html").read_text())
