"""Domain assignment, classification and additive migration on synthetic observations."""
from contextlib import closing, redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend import cli, database, store
from backend.common import write


REPO = dict(id=1, name="sample/tool", intro="audio recorder", day="2026-12-23")
EXTRACT = dict(summary="生成音频", scenario="", problem="", alternative="", payment="", tags=[])


class DomainTest(unittest.TestCase):
    def test_focus_filters_before_limit_and_respects_retries_and_manual_labels(self):
        repos = [dict(REPO, id=i, name=f"example/r{i}") for i in range(1, 6)]
        store.sync(self.db, {}, {"repos": repos})
        store.set_domain(self.db, 1, "视频与剪辑", 1)
        store.set_domain(self.db, 3, "视频与剪辑", 1)
        write(self.root/"intel/repo-zh.json", json.dumps({"4": {"summary": "视频处理"}}))
        store.set_domain(self.db, 4, "文档与数据", 1, root=self.root)
        for i in (2, 3):
            store.save_analysis(self.db, i, "mock", "v1", error="timeout")
        def video(limit):
            return [row["id"] for row in store.claim_candidates(
                self.db, limit, domain="视频与剪辑", root=self.root)]
        self.assertEqual(video(1), [1])
        self.assertEqual(video(2), [1])
        self.db.execute("UPDATE observation_analyses SET created_at='2020-01-01T00:00:00Z'")
        self.assertEqual(video(2), [1, 3])
        store.set_domain(self.db, 4, "", 1)
        self.assertEqual(video(2), [4, 3])
        self.assertEqual(len(store.claim_candidates(self.db, 5)), 5)

    def test_cli_default_is_local_and_all_remains_available(self):
        store.sync(self.db, {}, {"repos": [REPO, dict(REPO, id=2, intro="video clips")]})
        write(self.root / "data/focus.json", '{"domain":"视频与剪辑"}')
        for flags, expected in [([], 1), (["--domain", "all"], 2)]:
            out = io.StringIO()
            session = database.session(self.root)
            with patch.object(cli, "ROOT", self.root), patch("sys.argv", ["radar.py", "queue", *flags]), \
                    patch.object(cli.database, "session", return_value=session), redirect_stdout(out):
                self.assertEqual(cli.main(), 0)
            self.assertEqual(json.loads(out.getvalue())["total"], expected)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        database.initialize(self.root)
        self.db = database.connect(self.root / "data/radar.sqlite")
        self.addCleanup(self.db.close)

    def test_domain_version_upgrade_preserves_old_manual_override(self):
        store.sync(self.db, {}, {"repos": [REPO]})
        self.db.executescript("""
            DROP TABLE observation_domains;
            CREATE TABLE observation_domains(item_id INTEGER PRIMARY KEY REFERENCES observations(id),
                                             automatic TEXT NOT NULL, manual TEXT);
            INSERT INTO observation_domains VALUES(1,'音频与语音','文档与数据');
        """)
        database.initialize(self.root)
        backup = self.root / "data/backups/pre-domain-versions.sqlite"
        self.assertTrue(backup.is_file())
        row = store.get_item(self.db, 1, root=self.root)
        self.assertEqual((row["domain"], row["domain_version"]), ("文档与数据", 0))
        store.set_domain(self.db, 1, "", 1, expected_version=0, root=self.root)
        database.initialize(self.root)
        with self.assertRaises(store.RevisionConflict):
            store.set_domain(self.db, 1, "图像与设计", 1, expected_version=0, root=self.root)
        with closing(sqlite3.connect(backup)) as old:
            self.assertEqual(old.execute("SELECT * FROM observation_domains").fetchone(),
                             (1, "音频与语音", "文档与数据"))

    def test_empty_table_left_by_older_worker_is_backed_up_before_backfill(self):
        store.sync(self.db, {}, {"repos": [REPO]})
        with self.db:
            self.db.execute("DELETE FROM observation_domains")
        database.initialize(self.root)
        self.assertTrue((self.root/"data/backups/pre-domains.sqlite").is_file())
        self.assertEqual(store.list_items(self.db)["total"], 1)

    def test_migration_atomic_backed_up_and_idempotent(self):
        store.sync(self.db, {}, {"repos": [REPO]})
        store.save_analysis(self.db, 1, "demo", "v1", EXTRACT)
        store.review(self.db, 1, "user", "watch", "本机测试", revision=1)
        original = store.history(self.db, 1)
        self.db.execute("DROP TABLE observation_domains")
        write(self.root / "intel/repo-zh.json", json.dumps({"1": {"summary": "处理 PDF 文档"}}))
        with patch.object(store.categories, "automatic", side_effect=ValueError):
            with self.assertRaises(ValueError):
                database.initialize(self.root)
        table = "SELECT 1 FROM sqlite_master WHERE name='observation_domains'"
        self.assertIsNone(self.db.execute(table).fetchone())
        backup = self.root / "data/backups/pre-domains.sqlite"
        self.assertTrue(backup.is_file())
        with closing(sqlite3.connect(backup)) as old:
            self.assertIsNone(old.execute(table).fetchone())
            self.assertEqual(old.execute("SELECT note FROM observation_reviews").fetchone()[0], "本机测试")
        database.initialize(self.root)
        self.assertEqual(store.domains_by_url(self.db)["https://github.com/sample/tool"], "文档与数据")
        store.set_domain(self.db, 1, "图像与设计", 1)
        database.initialize(self.root)
        self.assertEqual(store.domain_counts(self.db)["图像与设计"], 1)
        self.assertEqual(store.history(self.db, 1), original)
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())

    def test_manual_override_persists_across_reindex_and_resets_to_latest_rule(self):
        store.sync(self.db, {}, {"repos": [REPO]})
        store.save_analysis(self.db, 1, "demo", "v1", EXTRACT)
        store.review(self.db, 1, "codex", "watch", "模拟", revision=1)
        original = store.history(self.db, 1)
        self.assertEqual(store.get_item(self.db, 1)["domain"], "音频与语音")
        row = store.set_domain(self.db, 1, "未分类", 1)
        self.assertEqual((row["domain"], row["domain_source"]), ("未分类", "manual"))
        revised = dict(REPO, introZh="批量导出视频")
        self.assertEqual(store.sync(self.db, {}, {"repos": [revised]}), 0)
        self.assertEqual(store.history(self.db, 1), original)
        self.assertFalse(store.claim_candidates(self.db, 1))
        self.assertEqual(store.domains_by_url(self.db)[row["url"]], "未分类")
        reset = store.set_domain(self.db, 1, "", 1)
        self.assertEqual((reset["domain"], reset["domain_source"]), ("视频与剪辑", "auto"))
        store.set_domain(self.db, 1, "运营与商业", 1)
        store.sync(self.db, {}, {"repos": [dict(REPO, intro="Python SDK")]})
        with self.assertRaises(store.RevisionConflict):
            store.set_domain(self.db, 1, "", 1)
        self.assertEqual(store.get_item(self.db, 1)["domain"], "运营与商业")
        self.assertEqual(store.set_domain(self.db, 1, "", 2)["domain"], "开发与运维")

    def test_invalid_input_does_not_change_assignment(self):
        store.sync(self.db, {}, {"repos": [REPO]})
        for domain in ("all", "other", " ", None, False):
            with self.assertRaises(ValueError):
                store.set_domain(self.db, 1, domain, 1)
        with self.assertRaises(LookupError):
            store.set_domain(self.db, 99, "", 1)
        with self.assertRaises(ValueError):
            store.set_domain(self.db, 1, "", True)
        self.assertEqual(store.get_item(self.db, 1)["domain_source"], "auto")

    def test_domain_and_stage_totals_and_duplicate_url(self):
        url = "https://github.com/mozilla/pdf.js/issues/10"
        self.db.execute("INSERT INTO leads VALUES (?,?,?,?,?,?,?,?)",
                        (url, "GitHub", REPO["day"], "Video export", "", "open", "", ""))
        need = dict(url=url, date=REPO["day"], source="GitHub", topic="image")
        store.sync(self.db, {"needs": [need]}, {"repos": [REPO]})
        item = store.get_item(self.db, 1)
        self.assertEqual(item["domain"], "文档与数据")
        store.set_domain(self.db, 1, "音频与语音", 1)
        self.assertEqual(store.domains_by_url(self.db)[url], "音频与语音")
        store.save_analysis(self.db, 1, "demo", "v1", EXTRACT)
        store.review(self.db, 1, "user", "research", "", revision=1)
        data = store.list_items(self.db, domain="音频与语音", ai="ready", q="missing")
        self.assertEqual(data["total"], 0)
        self.assertEqual(data["stage_counts"], dict(total=2, research=1, pending=1, ready=1,
                                                    ignored=0, watch=0, failed=0))
        self.assertEqual(data["domain_counts"], store.domain_counts(self.db))
        self.assertEqual(sum(data["domain_counts"].values()), 3)
        self.assertEqual(store.list_items(self.db)["stage_counts"], store.counts(self.db))

    def test_cli_queue_domain_filters_local_data(self):
        store.sync(self.db, {}, {"repos": [REPO, dict(REPO, id=2, intro="video clips")]})
        out = io.StringIO()
        with patch.object(cli, "ROOT", self.root), patch("sys.argv", ["radar.py", "queue", "--domain", "音频与语音"]), \
                patch.object(cli.database, "session", return_value=closing(self.db)), redirect_stdout(out):
            self.assertEqual(cli.main(), 0)
        self.assertEqual([r["id"] for r in json.loads(out.getvalue())["items"]], [1])
