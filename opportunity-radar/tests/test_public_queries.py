"""Settings and real pipeline handoff with synthetic upstream responses only."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from email.message import Message
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from backend import collection, database, pipeline
from backend.collectors import feeds, public_queries, sources
from backend.collectors.domain_queries import SAMPLES
from backend.common import UTC, run_lock, stamp
from backend.web import api
from backend.web.server import Dashboard


ENDPOINT = "/api/settings/queries"
VIDEO = SAMPLES[0].domain
CUSTOM = dict(domain=VIDEO, repos=["Studio/Clips"], issue="export frames",
              comments=["subtitle tools", "C++", "双语字幕"])


class PublicQueryTest(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / public_queries.PATH
        network = patch.object(sources, "fetch", side_effect=AssertionError("no network"))
        self.network = network.start()
        self.addCleanup(network.stop)
        self.version = self.request("read")["version"]

    def request(self, action, status=200, **fields):
        raw = json.dumps(dict(action=action, **fields)).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(raw))
        request = SimpleNamespace(path=ENDPOINT, headers=headers, rfile=BytesIO(raw))
        code, result = api.post(request, self.root)
        self.assertEqual(code, status, result)
        return result

    def test_preview_matches_domains_and_never_starts_a_job(self):
        defaults = self.request("read")
        self.assertEqual(len(defaults["rules"]), 7)
        self.assertEqual(defaults["rules"], defaults["defaults"])
        self.assertFalse(defaults["invalid"])
        self.assertFalse(self.path.parent.exists())
        collection.save(self.root, dict(collection.defaults(), days=4))
        with patch.object(public_queries, "datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 24, 1, tzinfo=UTC)
            response = self.request("preview", version=self.version, rule=CUSTOM)
        self.assertEqual(response["preview"], dict(
            github="is:issue repo:Studio/Clips created:>=2026-12-20 export frames in:title,body",
            hn=CUSTOM["comments"], limit=100))
        self.assertEqual(response["rules"], defaults["rules"])
        self.assertFalse(self.path.exists())
        self.network.assert_not_called()

    def test_one_domain_changes_other_rules_survive_reset_and_stale_edits(self):
        first = self.request("save", version=self.version, rule=CUSTOM)
        self.assertNotEqual(first["version"], self.version)
        self.assertEqual(first, self.request("read"))
        self.assertEqual(first["rules"][0], CUSTOM)
        other = dict(first["rules"][1], issue="audio cuts")
        second = self.request("save", version=first["version"], rule=other)
        self.request("reset", 409, version=first["version"], domain=VIDEO)
        self.request("preview", 409, version=first["version"], rule=CUSTOM)
        self.assertEqual(self.request("read"), second)
        with run_lock(self.root):
            self.request("save", 409, version=second["version"], rule=CUSTOM)
        reset = self.request("reset", version=second["version"], domain=VIDEO)
        self.assertEqual(reset["rules"][0], reset["defaults"][0])
        self.assertEqual(reset["rules"][1], other)
        self.assertEqual(reset["rules"][2:], reset["defaults"][2:])
        self.request("repair", 409, version=reset["version"])
        self.network.assert_not_called()

    def test_reject_unsafe_or_unbounded_inputs(self):
        invalid = [dict(issue=term) for term in (
            "", 42, "\nquery", "text repo:change", "owner/a", "a -secret", "abc oR xyz", "test  word",
            "a@b.com", "ghp_exampleexample", "127.0.0.1", "www.example.org", "字"*49, "aaa\u0000bbb",
        )]
        invalid.extend(dict(repos=value) for value in (
            [], None, [[1]], ["Studio/a", "studio/A"], ["https://example.org/x"],
            ["ok/.."], ["a/one repo:other"], ["bad--name/project"], ["a/one", "a/two", "a/3", "a/4", "a/5"],
            ["owner/"+("x."*40)+str(i) for i in range(4)],
        ))
        invalid.extend([dict(domain=d) for d in ("all", "未分类", "other", None, [])])
        invalid.extend([dict(domain=SAMPLES[1].domain), dict(comments=[]), dict(comments=["abc", "ABC"]),
                        dict(comments=["a", "b", "c", "d"]), dict(comments=["ok", {}]),
                        dict(comments=["invalid:word"]), dict(limit=200)])
        for patch_fields in invalid:
            with self.subTest(value=patch_fields):
                for action in ("preview", "save"):
                    response = self.request(action, 400, version=self.version, rule=dict(CUSTOM, **patch_fields))
                    self.assertNotIn("secret", response["error"])
        self.request("save", 400, rule=CUSTOM)
        self.request("read", 400, extra=True)
        self.request("reset", 400, domain="all", version=self.version)
        self.assertFalse(self.path.exists())
        self.network.assert_not_called()

    def test_malformed_file_blocks_collection_until_explicit_repair(self):
        state = self.request("save", version=self.version, rule=CUSTOM)
        doc = json.loads(self.path.read_text())
        for invalid in (b"\xff", b"{}", b'{"rules":[],"rules":[]}',
                        json.dumps(dict(doc, rules=doc["rules"][1:])).encode(),
                        json.dumps(dict(doc, rules=doc["rules"][::-1])).encode()):
            self.path.write_bytes(invalid)
            broken = self.request("read")
            self.assertTrue(broken["invalid"])
            self.assertEqual(broken["rules"], state["defaults"])
            self.request("save", 409, rule=CUSTOM, version=broken["version"])
            self.request("repair", 409, version=state["version"])
            with self.assertRaises(collection.InvalidSettings):
                pipeline.execute("collect", self.root)
            self.assertEqual(self.path.read_bytes(), invalid)
            self.assertFalse((self.root / "data/radar.sqlite").exists())
        fixed = self.request("repair", version=broken["version"])
        self.assertFalse(fixed["invalid"])
        self.assertEqual(public_queries.for_run(self.root), SAMPLES)
        self.network.assert_not_called()

    def test_unchanged_private_file_and_origin_guard(self):
        self.path.parent.mkdir()
        secret = self.path.parent / "private-note"
        secret.write_text("do not read")
        self.path.symlink_to(secret)
        self.request("read", 503)
        with self.assertRaises(collection.InvalidSettings):
            pipeline.execute("collect", self.root)
        self.assertEqual(secret.read_text(), "do not read")
        for origin, header in (("https://foreign.invalid", "collect"), ("http://127.0.0.1:8000", None)):
            req = SimpleNamespace(path=ENDPOINT, headers={"Origin": origin, "Host":"127.0.0.1:8000", "X-Radar":header},
                                  local=lambda: True, send=lambda code, payload: code)
            self.assertEqual(Dashboard.do_POST(req), 403)
        self.network.assert_not_called()

    def test_saved_queries_drive_only_permitted_feeds(self):
        self.root.joinpath("dashboard.html.in").write_text("<html>__DATA__</html>")
        collection.save(self.root, dict(collection.defaults(), sources=["GitHub","Hacker News"]))
        self.request("save", version=self.version, rule=CUSTOM)
        now = datetime.now(UTC)
        published = stamp(now - timedelta(days=1))

        def reply(url):
            parts = urlsplit(url)
            if parts.netloc == "api.github.com":
                return dict(items=[], total_count=0, incomplete_results=False)
            self.assertEqual(parts.netloc, "hn.algolia.com")
            term = parse_qs(parts.query)["query"][0]
            index = CUSTOM["comments"].index(term)
            return dict(hits=[dict(comment_text=body, objectID=n, story_title="Fixture", created_at=published)
                              for n,body in ((index+1,"需要"+term+"功能"),(90,"noise"))])

        self.network.side_effect = reply
        output = StringIO()
        with patch.object(feeds,"refresh_scout",return_value=dict(sampled=0,checked=0,problems=[])), \
                redirect_stdout(output), redirect_stderr(output):
            result = pipeline.execute("collect", self.root, domain=VIDEO, use_ai=False)
        self.assertEqual(result["status"], "ok")
        requests = [parse_qs(urlsplit(call.args[0]).query) for call in self.network.call_args_list]
        self.assertEqual(len(requests), 4)
        self.assertEqual([r["query"][0] for r in requests if "query" in r], CUSTOM["comments"])
        query, = (r["q"][0] for r in requests if "q" in r)
        self.assertIn("repo:Studio/Clips", query)
        self.assertIn("export frames in:title,body", query)
        self.assertNotIn("Comfy-Org", query)
        with database.session(self.root) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM leads").fetchone()[0], 3)
            receipts = list(db.execute("SELECT detail FROM runs"))
            self.assertEqual(api.get(self.root, ENDPOINT)[0], 404)
            payload = json.dumps(pipeline.status(db, self.root))
        # Returned public comments may naturally contain some terms; neither
        # the configuration nor the constructed query belongs in diagnostics.
        for item in [output.getvalue(), payload, result["summary"], *(r[0] for r in receipts),
                     (self.root / "reports/index.html").read_text()]:
            self.assertNotIn(CUSTOM["issue"], item)
            self.assertNotIn("Studio/Clips", item)

    def test_domain_and_request_budgets(self):
        self.request("save", version=self.version, rule=dict(CUSTOM, comments=["example"]))
        self.network.side_effect = lambda url: (dict(hits=[]) if "algolia" in url
                                                else dict(items=[], total_count=0, incomplete_results=False))
        samples = public_queries.for_run(self.root)
        now = datetime.now(UTC)
        sources.hn(now, SAMPLES[1].domain, samples=samples)
        self.assertNotIn("example", self.network.call_args.args[0])
        self.network.reset_mock()
        sources.github(now, samples=samples)
        sources.hn(now, samples=samples)
        self.assertEqual(self.network.call_count, 14)
        self.assertEqual([parse_qs(urlsplit(c.args[0]).query)["per_page"][0]
                          for c in self.network.call_args_list[:7]], ["100"]+["25"]*6)
