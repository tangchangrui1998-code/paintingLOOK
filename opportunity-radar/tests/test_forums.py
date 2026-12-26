"""Deterministic Discourse fixtures. No external calls or personal data."""
from datetime import datetime, timedelta
from email.utils import format_datetime
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

from backend import coverage, database
from backend.collectors import feeds, forums
from backend.common import UTC, stamp


NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
VIDEO = "视频与剪辑"
SHOTCUT = "https://forum.shotcut.org/latest.rss"


def rss(*items):
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:discourse="urn:forum">'
            '<channel><title>Test forum</title><link>https://forum.shotcut.org/</link>'
            '<link rel="next" href="https://other.invalid/page2"/>'
            + ''.join(items) + '</channel></rss>').encode()


def item(number=1, *, category="Help/How To", slug="export", link="", title="Cannot export clip",
         body="Timed out at 20%.", day=NOW, extra=""):
    url = link or "https://forum.shotcut.org/t/" + slug + "/" + str(number)
    date = format_datetime(day) if isinstance(day, datetime) else day
    return f"""<item><title>{escape(title)}</title><dc:creator>NOT_STORED</dc:creator>
      <category>{escape(category)}</category><link>{escape(url)}</link>
      <description><![CDATA[{body}]]></description><pubDate>{date}</pubDate>{extra}
      <guid isPermaLink="false">external.invalid/{number}</guid></item>"""


class ForumFeedTests(TestCase):
    def read(self, raw):
        with patch.object(forums, "fetch", return_value=raw) as fetch:
            result = forums.read("Shotcut", NOW - timedelta(days=1))
        fetch.assert_called_once_with(SHOTCUT)
        return result

    def test_seven_real_feed_shapes_have_fixed_hosts_and_categories(self):
        categories = {"Shotcut": "Suggestion", "Audacity": "macOS", "Krita Artists": "Feature Requests",
                      "n8n": "Questions", "LibreOffice": "English", "Docker": "Compose", "Frappe": "ERPNext"}
        self.assertEqual(set(forums.FORUMS), set(categories))
        for source, category in categories.items():
            forum = forums.FORUMS[source]
            base = "https://" + urlsplit(forum.url).netloc
            raw = rss(item(link=base + "/t/a-short-question/45", category=category),
                      item(2, category="Announcements"), item(3, category="Job"))
            with self.subTest(source=source), patch.object(forums, "fetch", return_value=raw) as fetch:
                rows, detail = forums.read(source, NOW, domain=forum.domain)
                fetch.assert_called_once_with(forum.url)
                self.assertEqual([r[0] for r in rows], [base + "/t/45"])
                self.assertEqual(forums.diagnosis(detail), dict(truncated=False, skipped=0))

    def test_exactly_one_page_even_with_more_items_or_a_next_link(self):
        for count in (29, 30, 31, 79):
            rows, detail = self.read(rss(*(item(i + 1) for i in range(count))))
            self.assertEqual(len(rows), min(count, 30))
            self.assertEqual(forums.diagnosis(detail)["truncated"], count >= 30)
            self.assertNotIn("https://forum.shotcut.org/t/31", [row[0] for row in rows])

    def test_renamed_topics_time_window_and_non_demand_categories(self):
        raw = rss(item(slug="new"), item(slug="old", title="Previous title"),
                  item(2, category="Tutorial"), item(3, category="Made with Shotcut"),
                  item(4, extra="<discourse:topicPinned>true</discourse:topicPinned>"),
                  item(5, extra="<discourse:topicArchived>true</discourse:topicArchived>"),
                  item(6, day=NOW-timedelta(days=1, seconds=1)), item(7, day=NOW-timedelta(days=1)),
                  item(8, day=NOW+timedelta(minutes=1)))
        rows, detail = self.read(raw)
        self.assertEqual(rows[0][2], "Cannot export clip")
        with database.connect(":memory:") as db:
            self.addCleanup(db.close)
            self.assertEqual(feeds.store(db, "Shotcut", rows, NOW-timedelta(days=1), NOW, detail), (2, 2))
            self.assertEqual([r[0].split("/")[-1] for r in db.execute("SELECT url FROM leads ORDER BY url")],
                             ["1", "7"])

    def test_only_public_short_text_and_original_topic_survive(self):
        raw = rss(item(title="A &amp; B", body='<p>Can I batch <b>export</b>?</p>'
                       '<pre>NOT_STORED</pre><aside><b>NOT_STORED</b></aside>'
                       '<a href="https://other.invalid">NOT_STORED</a><script>NOT_STORED</script>'
                       '<img src="https://other.invalid"><blockquote>NOT_STORED</blockquote>'),
                  item(2, body="Authorization: NOT_STORED"), item(3, title="contact＠example.org"),
                  item(4, body="long text " * 100))
        rows, detail = self.read(raw)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0][2], "A & B")
        self.assertIn("Can I batch export", rows[0][3])
        self.assertEqual(rows[1][3], "")
        self.assertEqual(len(rows[2][3]), 450)
        self.assertNotIn("NOT_STORED", str((rows, detail)))
        self.assertNotIn("other.invalid", str((rows, detail)))

    def test_bad_origins_malformed_dates_and_replies_are_never_merged(self):
        origin = "https://forum.shotcut.org"
        urls = [origin + u for u in ("/t/11/3", "/t/slug/11/3", "/t/11#reply", "/t/11?x=1", "/t/0",
                                     "/posts/12", "/t/01", "/t/slug/abc", "/t/15\\X/12", "/t/1\n/12")]
        urls += ["http://forum.shotcut.org/t/12", "https://user@forum.shotcut.org/t/12",
                 "https://forum.shotcut.org.evil.invalid/t/12", "https://other.invalid/t/12"]
        for url in urls:
            self.assertEqual(forums.canonical_topic(url), "", url)
        rows, detail = self.read(rss(item(), *(item(link=url) for url in urls),
                                     item(link="https://forums.docker.com/t/12"),
                                     item(day="no date"), item(day="Fri, 25 Dec 2026 10:00:00")))
        self.assertEqual(len(rows), 1)
        self.assertEqual(forums.diagnosis(detail)["skipped"], len(urls)+3)

    def test_changing_reply_counts_do_not_create_new_text_and_closed_status_survives(self):
        def post(count, closed):
            footer = f'<p><small>{count} posts - 2 participants</small></p><p><a>Read full topic</a></p>'
            rows, _ = self.read(rss(item(body='<p>Original question</p>' + footer,
                                         extra=f"<discourse:topicClosed>{closed}</discourse:topicClosed>")))
            return rows[0]
        first = post(2, "false")
        last = post(5, "true")
        self.assertEqual(first[:-1], last[:-1])
        self.assertEqual(first[3], "Original question")
        self.assertEqual(last[4], "closed")

    def test_parser_fails_closed_on_size_entities_broken_or_empty_feeds(self):
        samples = [b"<rss/>", b"<html>Login</html>", b"<rss>", b"\xff", rss(), rss(item(day="bad")),
                   b"<!--x--><!DOCTYPE rss><rss/>", b"a" * 2_000_001, rss(item()).replace(b"<rss ", b"<rss\0 ")]
        for value in samples:
            with self.subTest(size=len(value)), self.assertRaises(ValueError):
                self.read(value)

    def test_fetch_is_limited_to_catalog_urls_with_no_redirects(self):
        with patch.object(forums, "build_opener") as create:
            with self.assertRaises(ValueError):
                forums.fetch(SHOTCUT+"?q=private")
            with self.assertRaises(ValueError):
                forums.read("Shotcut", NOW, "文档与数据")
            create.assert_not_called()
            response = create.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b"rss"
            self.assertEqual(forums.fetch(SHOTCUT), b"rss")
            self.assertIsNone(create.call_args.args[0].redirect_request(None, None, 302, "", {}, "https://other.invalid"))
            self.assertEqual(create.return_value.open.call_args.args[0].full_url, SHOTCUT)
            response.read.assert_called_once_with(2_000_001)
            response.status = 206
            with self.assertRaises(ValueError):
                forums.fetch(SHOTCUT)

    def test_retry_after_dates_seconds_invalid_values_and_expiry(self):
        cases = [(429, "120", 120), (429, "1", 60), (429, "", 900), (429, "unknown", 900),
                 (503, format_datetime(NOW+timedelta(hours=2), usegmt=True), 7200)]
        for code, value, delay in cases:
            error = HTTPError(SHOTCUT, code, "PRIVATE", {"Retry-After":value}, None)
            detail = forums.retry_detail(error, NOW)
            info = forums.diagnosis(detail)
            self.assertEqual(info, dict(failure=f"HTTP {code}", retry_at=stamp(NOW+timedelta(seconds=delay))))
            self.assertNotIn("PRIVATE", detail)
        db = database.connect(":memory:")
        self.addCleanup(db.close)
        with db:
            feeds._record(db, stamp(NOW), "Shotcut", 0, 0, False, detail, "all")
        self.assertTrue(forums.cooldown(db, "Shotcut", NOW+timedelta(seconds=7199)))
        self.assertFalse(forums.cooldown(db, "Audacity", NOW))
        self.assertFalse(forums.cooldown(db, "Shotcut", NOW+timedelta(hours=2)))
        self.assertFalse(forums.diagnosis("HTTP 429 · 可重试 2026-15-10T00:00:00+00:00"))
        self.assertFalse(forums.diagnosis("HTTP 429 · 可重试 PRIVATE"))
        self.assertEqual(forums.retry_detail(HTTPError(SHOTCUT, 503, "x", {}, None), NOW), "HTTP 503")

    def test_all_domain_receipts_only_propagate_to_applicable_domains(self):
        db = database.connect(":memory:")
        self.addCleanup(db.close)
        with db:
            feeds._record(db, stamp(NOW), "Shotcut", 5, 4, True, "RSS 单页 · 检查 30 条 · 异常 2 条", "all")
        with patch.object(coverage.collection, "load", return_value={"sources":["Shotcut"]}):
            data = coverage.read(db, None)["scopes"]
        self.assertEqual(feeds.receipts(db, "音频与语音"), [])
        self.assertEqual(len(feeds.receipts(db, VIDEO)), 1)
        self.assertNotIn("Shotcut", data["音频与语音"])
        for scope in ("latest", "all", VIDEO):
            self.assertTrue(data[scope]["Shotcut"]["truncated"])
            self.assertEqual(data[scope]["Shotcut"]["skipped"], 2)
