"""Temporary on-disk databases. No outbound requests, credentials or real reviews."""
from contextlib import closing
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from backend import ai, collection, config, database, pipeline, store
from backend.collectors import feeds
from backend.common import run_lock, stamp


def fake_feed(since, *, domain):
    return [
        (f"https://github.com/test/project/issues/{i}", stamp(since + timedelta(days=1)),
         "batch exports " + str(i), "two clips were missing", "open")
        for i in (1, 2)
    ], "synthetic"


EXTRACT = dict(summary="导出后缺少两个文件", scenario="批量导出", problem="缺失",
               alternative="未知", payment="未知", tags=["导出"])


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.root.joinpath("dashboard.html.in").write_text("<html>__DATA__</html>")
        self.fake(feeds, "SOURCES", {"GitHub": fake_feed})
        self.fake(feeds, "refresh_scout", return_value=dict(problems=[], sampled=0, checked=0))
        self.provider = self.fake(config, "load_provider",
                                  return_value=config.Provider("custom", "demo-flash", "http://example.invalid/v1"))
        self.model = self.fake(ai, "analyze", return_value=EXTRACT)

    def enable_fixture(self):
        self.provider.return_value = config.Provider(
            "custom", "demo-flash", "https://example.invalid/v1", "mock-test-only")

    def fake(self, *args, **kwargs):
        mock = patch.object(*args, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def run_job(self, action="collect", **kwargs):
        return pipeline.execute(action, self.root, **kwargs)


class PipelineTest(Fixture):
    def test_personal_focus_applies_to_collection_and_separate_analysis(self):
        self.enable_fixture()
        path = self.root / "data/focus.json"
        path.parent.mkdir()
        path.write_text('{"domain":"视频与剪辑"}')
        def mixed(since, *, domain):
            self.assertEqual(domain, "视频与剪辑")
            rows, note = fake_feed(since, domain=domain)
            rows[1] = (*rows[1][:2], "PDF export", "spreadsheet", "open")
            return rows, note
        with patch.object(feeds, "SOURCES", {"GitHub": mixed}):
            result = self.run_job()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(feeds.refresh_scout.call_args.kwargs["domain"], "视频与剪辑")
        self.assertIn("视频与剪辑", result["summary"])
        self.assertEqual(self.model.call_count, 1)
        self.assertNotIn("PDF", self.model.call_args.args[0]["title"])
        self.run_job("analyze")
        self.assertEqual(self.model.call_count, 1)
        with database.session(self.root) as db:
            self.assertEqual(pipeline.status(db, self.root)["focus_domain"], "视频与剪辑")
        path.write_text('{"domain":"all"}')
        self.run_job("analyze")
        self.assertEqual(self.model.call_count, 2)
        self.assertEqual(self.model.call_args.args[0]["title"], "PDF export")

    def test_invalid_focus_cannot_expand_a_job(self):
        self.enable_fixture()
        path = self.root / "data/focus.json"
        path.parent.mkdir()
        for text in ("{", "null", '{"domain":"unknown"}', '{"domain":"未分类"}'):
            path.write_text(text)
            with self.assertRaises(ValueError):
                self.run_job()
        self.model.assert_not_called()
        feeds.refresh_scout.assert_not_called()
        self.run_job("index")
        with database.session(self.root) as db:
            self.assertEqual(pipeline.status(db, self.root)["focus_domain"], "invalid")
            self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0], 0)

    def test_automatic_backup_and_repeated_index(self):
        folder = self.root / "data"
        folder.mkdir()
        with closing(sqlite3.connect(folder / "radar.sqlite")) as db:
            db.execute("CREATE TABLE legacy(note TEXT)")
            db.execute("INSERT INTO legacy VALUES('original')")
            db.commit()
        self.run_job()
        backup = folder / "backups/pre-workbench.sqlite"
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute("SELECT note FROM legacy").fetchone()[0], "original")
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='pipeline_runs'").fetchone())
        self.run_job("index")
        self.assertEqual(self.run_job()["added"], 0)
        self.model.assert_not_called()
        with database.session(self.root) as db:
            self.assertEqual(store.counts(db)["total"], 2)
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(len(pipeline.runs(db)), 3)

    def test_run_with_and_without_ai(self):
        self.enable_fixture()
        self.run_job(use_ai=False)
        self.model.assert_not_called()
        with database.session(self.root) as db:
            store.review(db, 2, "user", "watch", "private user note")
            store.review(db, 2, "codex", "ignored", "private agent note")
        self.run_job(limit=1)
        self.run_job("analyze")
        self.run_job("analyze")
        self.assertEqual(self.model.call_count, 2)
        for call in self.model.call_args_list:
            self.assertEqual(set(call.args[0]), {"source", "kind", "title", "excerpt"})
            self.assertIs(call.kwargs["provider"], self.provider.return_value)
        with database.session(self.root) as db:
            status = pipeline.status(db)
            self.assertEqual(status["counts"]["ready"], 2)
            self.assertEqual(status["counts"]["watch"], 1)
            self.assertEqual(store.history(db, 2)["analyses"][0]["model"], "demo-flash")
            self.assertEqual(store.get_item(db, 2)["reviews"]["codex"]["stage"], "ignored")
        self.run_job("index")
        html = self.root.joinpath("reports/index.html").read_text()
        for hidden in ("private user note", "private agent note", EXTRACT["summary"]):
            self.assertNotIn(hidden, html)
        self.assertFalse(self.root.joinpath("reports/aliyun/index.html").exists())

    def test_provider_failure_preserves_feed_and_defers_item(self):
        self.enable_fixture()
        self.model.side_effect = ai.AnalysisError("rate_limited", stop_batch=True)
        result = self.run_job()
        self.assertEqual(result["status"], "partial")
        self.assertIn("rate_limited", result["summary"])
        self.model.assert_called_once()
        with database.session(self.root) as db:
            self.assertEqual(len(store.claim_candidates(db, 5)), 1)
            self.assertEqual(store.counts(db)["failed"], 1)
            self.assertEqual(store.counts(db)["total"], 2)
        self.assertTrue(self.root.joinpath("reports/inbox.json").exists())

    def test_interrupted_job_and_lock(self):
        self.run_job("index")
        with database.session(self.root) as db:
            with db:
                db.execute("UPDATE pipeline_runs SET status='running',finished=NULL")
        with run_lock(self.root), self.assertRaises(BlockingIOError):
            self.run_job()
        self.run_job("index")
        with database.session(self.root) as db:
            self.assertEqual([r["status"] for r in pipeline.runs(db)], ["ok", "error"])
        with patch.object(pipeline, "_index", side_effect=ValueError("private input")):
            with self.assertRaises(ValueError):
                self.run_job()
        with database.session(self.root) as db:
            last = pipeline.status(db)["last_run"]
            self.assertEqual(last["status"], "error")
            self.assertNotIn("private input", last["summary"])
            self.assertIsNotNone(last["finished"])

    def test_partial_source(self):
        def fail(_, *, domain):
            raise TimeoutError("untrusted content")
        with patch.object(feeds, "SOURCES", {"GitHub": fake_feed, "test": fail}):
            result = self.run_job()
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["failed"], ["test"])
        self.assertEqual(result["added"], 2)
        with database.session(self.root) as db:
            self.assertNotIn("untrusted content", json.dumps(pipeline.status(db)))

    def test_failed_review_does_not_block_sampling_or_replace_export(self):
        self.run_job("index")
        export = self.root / "reports/index.html"
        previous = export.read_bytes()
        (self.root / "reviews").mkdir()
        bad = self.root / "reviews/2020-01-01.json"
        bad.write_text("private-marker")
        result = self.run_job()
        self.assertEqual(result["status"], "partial")
        self.assertIn("2020-01-01", result["summary"])
        self.assertNotIn("private-marker", str(result))
        self.assertEqual(result["added"], 2)
        self.assertEqual(export.read_bytes(), previous)
        with database.session(self.root) as db:
            self.assertEqual(store.counts(db)["total"], 2)
        bad.write_text('{"decision":"observe","coverage":"sample","items":[]}')
        self.assertEqual(self.run_job("index")["status"], "ok")
        self.assertNotEqual(export.read_bytes(), previous)

    def test_configuration_rejects_public_or_linked_file(self):
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}):
            path = self.root / "data/deepseek.key"
            path.parent.mkdir()
            path.write_text("fictional value")
            path.chmod(0o644)
            self.assertFalse(config.deepseek_key(self.root))
            path.write_text("fixture-only-test")
            path.chmod(0o600)
            self.assertTrue(config.deepseek_key(self.root))
            path.rename(path.with_suffix(".tmp"))
            path.symlink_to(path.with_suffix(".tmp"))
            self.assertFalse(config.deepseek_key(self.root))


class CollectionTest(Fixture):
    def test_disabled_sources_and_scout_are_skipped_and_cli_overrides_are_temporary(self):
        github = self.fake(feeds, "refresh_scout")
        called = []

        def hn(since, *, domain):
            self.assertEqual(domain, "视频与剪辑")
            called.append(since)
            return [], "synthetic"
        self.fake(feeds, "SOURCES", {"GitHub": fake_feed, "Hacker News": hn})
        settings = dict(domain="视频与剪辑", days=12, limit=1, sources=["Hacker News"])
        collection.save(self.root, settings)
        result = self.run_job()
        self.assertEqual(result["added"], 0)
        self.assertIsNone(result["discovery"])
        self.assertIn("近 12 天", result["summary"])
        self.run_job(days=4)
        self.assertEqual(len(called), 2)
        self.assertAlmostEqual((called[1] - called[0]).total_seconds(), 8 * 86400, delta=10)
        github.assert_not_called()
        self.assertEqual(collection.load(self.root), settings)

    def test_cli_batch_override_does_not_change_saved_defaults(self):
        self.enable_fixture()
        collection.save(self.root, dict(domain="all", days=7, limit=1, sources=["GitHub"]))
        self.run_job(limit=2)
        self.assertEqual(self.model.call_count, 2)
        self.assertEqual(collection.load(self.root)["limit"], 1)
