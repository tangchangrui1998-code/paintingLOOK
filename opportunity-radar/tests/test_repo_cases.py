"""Synthetic scouting data only. No remote calls, repository settings or personal notebooks."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend import repo_cases as cases
from backend.common import write


DAY = "2026-01-01"
STUDY = dict(product="文件导出", design="逐项核对", distribution="开发者社区", monetization="未核实",
             limits="未覆盖大文件", test="确认频率", urls=["https://github.com/example/export"])


class RepoCaseTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / cases.FILE
        self.repo = dict(id=10, name="example/export", day=DAY, intro="Export tool")
        self.snapshot([self.repo])
        write(self.root / "intel/repo-zh.json", json.dumps({"10": {"summary": "批量导出"}}))
        self.watch = self.root / "intel/watch.json"
        write(self.watch, "[]")

    def snapshot(self, rows):
        write(self.root / f"data/scout/{DAY}.json", json.dumps({"repos": rows}))

    def change(self, action, ident=10):
        return cases.change(self.root, {"action": action, "id": ident})["items"]

    def test_idempotent_request_survives_dropping_out_and_unflagging(self):
        self.assertEqual(cases.feed(self.root), {"items": []})
        self.assertFalse(self.file.exists())
        row, = self.change("flag")
        self.assertEqual(row["intro"], "批量导出")
        self.assertFalse(cases.pending(self.root)["items"])
        self.snapshot([])
        requested, = self.change("request")
        with patch.object(cases, "_today", return_value="2099-01-01"):
            self.assertEqual(self.change("request"), [requested])
        unflagged, = self.change("unflag")
        self.assertFalse(unflagged["flagged"])
        self.assertEqual(len(cases.pending(self.root)["items"]), 1)
        self.assertEqual(self.change("cancel"), [])
        self.assertEqual(self.watch.read_text(), "[]")

    def test_cli_and_retention_of_completed_work(self):
        self.change("request")
        self.assertTrue(self.change("cancel")[0]["flagged"])
        with self.assertRaises(ValueError):
            cases.publish(self.root, 10, STUDY)
        self.change("request")
        with patch.object(cases, "ROOT", self.root):
            output = StringIO()
            with patch("sys.argv", ["cmd", "pending"]), redirect_stdout(output):
                cases.main()
            self.assertEqual(json.loads(output.getvalue()), cases.pending(self.root))
            with patch("sys.argv", ["cmd", "publish", "10"]), redirect_stdout(StringIO()), \
                    patch("sys.stdin", StringIO(json.dumps(STUDY))):
                cases.main()
        self.assertEqual(cases.pending(self.root), {"items": []})
        self.change("unflag")
        row, = self.change("cancel")
        self.assertEqual(row["study"], dict(STUDY, date=cases._today()))
        self.assertFalse(self.change("request")[0]["requested"])
        self.assertFalse((self.file.stat().st_mode & 0o077))
        self.assertFalse((self.root / "reports").exists())

    def test_reject_untrusted_or_unknown_repositories_and_extra_fields(self):
        self.snapshot([self.repo, dict(self.repo, id=20, private=True)])
        for ident in (True, "10", 0, -1, 1.5, None):
            with self.assertRaises(ValueError):
                self.change("flag", ident)
        for ident in (20, 21):
            with self.assertRaises(LookupError):
                self.change("flag", ident)
        for extra in (dict(action="publish"), dict(name="someone/else"), dict(action=[])):
            with self.assertRaises(ValueError):
                cases.change(self.root, {**dict(action="flag", id=10), **extra})
        self.assertFalse(self.file.exists())

    def test_sources_dates_and_pending_state_are_protected(self):
        self.change("request")
        original = self.file.read_bytes()
        for bad in (dict(product=" "), dict(date=DAY), dict(urls=[]),
                    dict(urls=["https://github.com/example/else"]),
                    dict(urls=STUDY["urls"] + ["http://example.org"]),
                    dict(urls=STUDY["urls"] + ["https://a@example.org"]),
                    dict(urls=STUDY["urls"] + ["javascript:alert(1)"])):
            with self.assertRaises(ValueError):
                cases.publish(self.root, 10, {**STUDY, **bad})
            self.assertEqual(self.file.read_bytes(), original)
        write(self.file, "not a queue")
        with self.assertRaises(ValueError):
            self.change("unflag")
        self.assertEqual(self.file.read_text(), "not a queue")

    def test_concurrent_requests_do_not_overwrite_each_other(self):
        self.snapshot([dict(self.repo, id=n, name=f"example/task{n}") for n in range(1, 11)])
        with ThreadPoolExecutor(max_workers=4) as workers:
            list(workers.map(lambda n: self.change("request", n), range(1, 11)))
        self.assertEqual({row["id"] for row in cases.pending(self.root)["items"]}, set(range(1, 11)))
