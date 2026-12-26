"""Read-only feed diagnostics on disposable SQLite ledgers."""
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from backend import collection, coverage, database
from backend.collectors import feeds, sources
from backend.web import api


VIDEO = "视频与剪辑"
DOCS = "文档与数据"


class CoverageTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        database.initialize(self.root)
        self.db = database.connect(self.root / "data/radar.sqlite")
        self.addCleanup(self.db.close)

    def store(self, day, domain, ok=True, detail="", source="GitHub", examined=0, added=0):
        stamp = "2026-12-%02dT10:00:00+00:00" % day
        with self.db:
            feeds._record(self.db, stamp, source, examined, added, ok, detail, domain)
        return stamp

    def read(self):
        before = self.db.total_changes
        result = coverage.read(self.db, self.root)
        self.assertEqual(self.db.total_changes, before)
        return result["scopes"]

    def test_attempt_and_success_are_independent_for_each_scope(self):
        first = self.store(10, "all")
        second = self.store(11, VIDEO)
        self.store(12, VIDEO, ok=False, detail="TimeoutError")
        docs = self.store(13, DOCS)
        data = self.read()
        self.assertEqual(data["latest"]["GitHub"]["started"], docs)
        self.assertEqual(data["all"]["GitHub"]["started"], first)
        self.assertEqual(data["音频与语音"]["GitHub"]["started"], first)
        self.assertEqual(data[VIDEO]["GitHub"]["failure"], "TimeoutError")
        self.assertEqual(data[VIDEO]["GitHub"]["last_success"], second)
        self.assertEqual(data[DOCS]["GitHub"]["last_success"], docs)
        fail = self.store(14, "all", ok=False, detail="HTTP 503")
        data = self.read()
        self.assertEqual(data[VIDEO]["GitHub"]["started"], fail)
        self.assertEqual(data[VIDEO]["GitHub"]["last_success"], second)
        self.assertEqual(data[VIDEO]["GitHub"]["success_domain"], VIDEO)
        self.assertEqual(data["latest"]["GitHub"]["success_domain"], DOCS)
        self.assertEqual(data["all"]["GitHub"]["last_success"], first)
        self.assertEqual(data["all"]["GitHub"]["failure"], "HTTP 503")

    def test_truncation_comes_from_source_flags_and_never_from_match_count(self):
        now = datetime(2026, 12, 12, tzinfo=timezone.utc)
        capped = dict(items=[], total_count=0, incomplete_results=True)
        with patch.object(sources, "fetch", return_value=capped):
            _, detail = sources.github(now, domain=VIDEO)
        self.store(10, VIDEO, detail=detail)
        self.store(11, DOCS, detail="文档与数据 · 1 组抽样", examined=25)
        atom = b"<feed>" + b"<entry/>" * 101 + b"</feed>"
        with patch.object(sources, "fetch", return_value=atom):
            _, detail = sources.producthunt(now)
        self.store(12, "all", detail=detail, source="Product Hunt")
        data = self.read()
        self.assertEqual(data[VIDEO]["GitHub"]["limited"], [VIDEO])
        self.assertNotIn("limited", data[DOCS]["GitHub"])
        self.assertTrue(data["latest"]["Product Hunt"]["truncated"])

    def test_partial_query_retains_counts_but_no_error_payload(self):
        self.store(10, "all", ok=False, detail=VIDEO+" · HTTP 429，已完成 3/9 组，保留已取资料",
                   source="Hacker News", examined=8, added=1)
        self.store(11, "all", ok=False, detail="HTTP 403 · PRIVATE_COOKIE")
        self.store(12, "all", detail="可能截断 PRIVATE_OTHER", source="Product Hunt")
        data = self.read()
        hn = data["latest"]["Hacker News"]
        self.assertEqual((hn["completed"], hn["planned"], hn["interrupted"]), (3, 9, VIDEO))
        self.assertEqual((hn["examined"], hn["added"], hn["failure"]), (8, 1, "HTTP 429"))
        self.assertIsNone(hn["last_success"])
        self.assertNotIn("PRIVATE", json.dumps(data))

    def test_legacy_rows_remain_global_even_without_scope_table(self):
        with self.db:
            self.db.execute("INSERT INTO runs VALUES(NULL,'2026-12-10','GitHub',8,2,1,'old')")
        for remove in (False, True):
            if remove:
                self.db.execute("DROP TABLE run_scopes")
            data = self.read()
            self.assertIsNone(data["latest"]["GitHub"]["domain"])
            self.assertEqual(data["latest"]["GitHub"]["added"], 2)
            self.assertFalse(data[VIDEO])
            self.assertFalse(data["all"])

    def test_runs_snapshot_is_read_only_and_handles_invalid_settings(self):
        settings = dict(collection.defaults(), sources=["GitHub"])
        (self.root / collection.PATH).write_text(json.dumps(settings))
        with self.db:
            self.db.execute("INSERT INTO pipeline_runs(started,action,status,summary) "
                            "VALUES('2026-12-10','index','ok','fixture')")
        original = coverage.read

        def check(db, root):
            self.assertTrue(db.in_transaction)
            self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0], 1)
            return original(db, root)

        with patch.object(coverage, "read", side_effect=check):
            code, data = api.get(self.root, "/api/runs")
        self.assertEqual(code, 200)
        self.assertEqual(data["items"][0]["action"], "index")
        self.assertEqual(data["coverage"]["enabled"], ["GitHub"])
        self.assertEqual(data["coverage"]["available"], list(feeds.SOURCES))
        self.assertEqual(data["coverage"]["scopes"]["latest"], {})
        (self.root / collection.PATH).write_text('{"sources": []}')
        code, data = api.get(self.root, "/api/runs")
        self.assertEqual(code, 200)
        self.assertIsNone(data["coverage"]["enabled"])
        self.assertEqual(data["items"][0]["action"], "index")
