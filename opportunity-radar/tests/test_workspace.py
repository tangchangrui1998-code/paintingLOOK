"""Offline contract tests for the Vue workspace and the legacy report export."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import validation
from backend import config, database, store
from backend.collectors import feeds
from backend.common import UTC, stamp, write
from backend.reports import snapshot
from backend.web import api


# Deliberately cross midnight in Beijing to exercise reporting-day cutoffs.
NOW = datetime(2026, 9, 8, 16, 5, tzinfo=UTC)
DAY = "2026-09-09"
POST = "https://www.reddit.com/r/comfyui/comments/abc123/batch/"
ISSUE = "https://github.com/example/project/issues/7"


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        database.initialize(self.root)
        self.put("reviews/" + DAY + ".json", dict(decision="继续观察", coverage="测试", items=[]))
        self.put("intel/reelpreflight.json", [
            dict(url=POST, topic="批量生成", date=DAY, note="批量生成视频",
                 question="How did you check the files?")
        ])
        self.put("intel/needs/" + DAY + ".jsonl",
                 [DAY, "Reddit", "批量生成", "未核实付费", "批量生成视频", POST])
        self.put("data/scout/" + DAY + ".json", dict(repos=[
            dict(id=18, name="sample/tools", day=DAY, stars=505, forks=3, intro="Batch tools")
        ]))
        self.put("intel/repo-zh.json", {"18": {"summary": "批处理工具"}})
        self.put("data/scout/status.json", dict(sampled=1, checked=1, problems=[]))
        self.put("data/validation.json", dict(synced=stamp(NOW), rows=[]))
        write(self.root / "research/2026-09-07-sample/index.html", "<title>Sample study</title>")
        with database.session(self.root) as db, db:
            for number, delta in enumerate((0, -90, -91, 1)):
                db.execute("INSERT INTO leads VALUES(?,?,?,?,?,?,?,?)",
                           (ISSUE + str(number), "GitHub", stamp(NOW + timedelta(days=delta)),
                            "ComfyUI video queue", "Example </script>", "open", stamp(NOW), stamp(NOW)))
            for ok, detail in ((1, "old"), (0, "source failure")):
                db.execute("INSERT INTO runs VALUES(NULL,?,?,?,?,?,?)",
                           (stamp(NOW), "GitHub", 4, 0, ok, detail))

    def put(self, name, obj):
        write(self.root / name, json.dumps(obj, ensure_ascii=False))

    def request(self, path="/api/workspace", now=NOW):
        with patch.object(api, "datetime") as clock:
            clock.now.return_value = now
            code, payload = api.get(self.root, path)
        # Compare JSON representations as received by the web client.
        return code, json.loads(json.dumps(payload, allow_nan=False))

    def files(self):
        return {path.relative_to(self.root): (path.stat().st_mtime_ns, path.read_bytes())
                for path in self.root.rglob("*") if path.is_file()}

    def test_matches_local_export_and_preserves_mirror_boundary(self):
        write(self.root / "dashboard.html.in", "__DATA__")
        with database.session(self.root) as db, redirect_stdout(StringIO()):
            snapshot.render(db, NOW, self.root, finalize=True)
        reports = self.root / "reports"
        raw = (reports / "index.html").read_text()
        self.assertNotIn("</script>", raw)
        code, data = self.request()
        self.assertEqual(code, 200)
        self.assertEqual(data, json.loads(raw))
        self.assertEqual(data["today"], DAY)
        self.assertEqual(data["generated"], DAY + " 00:05")
        self.assertEqual(data["clock"], stamp(NOW))
        self.assertEqual([r["url"] for r in data["leads"]], [ISSUE + "0", ISSUE + "1"])
        self.assertEqual([r["detail"] for r in data["sources"]], ["source failure"])
        self.assertEqual(data["reviews"][0]["decision"], "继续观察")
        self.assertEqual(data["needs"][0]["url"], POST)
        self.assertEqual(data["outreach"][0]["question"], "How did you check the files?")
        self.assertEqual(data["discovery"]["repos"][0]["introZh"], "批处理工具")
        self.assertEqual(data["discovery"]["status"]["checked"], 1)
        self.assertEqual(data["research"][0]["title"], "Sample study")
        self.assertNotIn("mirror", data)
        mirror = json.loads((reports / "aliyun/index.html").read_text().split("\n", 1)[1])
        self.assertTrue(mirror["mirror"])
        self.assertFalse({"outreach", "research", "discovery"}.intersection(mirror))
        self.assertNotIn("source failure", mirror["sources"][0]["detail"])

    def test_reads_current_cache_and_never_rebuilds_reports(self):
        self.assertFalse((self.root / "reports").exists())
        before = self.files()
        with patch.object(snapshot, "render", side_effect=AssertionError("unexpected render")), \
                patch.object(validation, "sync", side_effect=AssertionError("unexpected sync")):
            code, data = self.request()
            self.assertEqual(code, 200)
            self.assertEqual(data["validation"], {"synced": stamp(NOW), "rows": []})
            self.assertEqual(before, self.files())
            # The on-demand API must not serve a stale export or republish it.
            write(self.root / "reports/index.html", "stale export")
            self.put("data/scout/status.json", {"problems": ["offline"]})
            self.put("data/validation.json", {"invalid": True})
            before = self.files()
            code, fresh = self.request(now=NOW + timedelta(days=1))
            self.assertEqual(code, 200)
            self.assertEqual(fresh["today"], "2026-09-10")
            self.assertEqual(fresh["discovery"]["status"]["problems"], ["offline"])
            self.assertIsNone(fresh["validation"])
            self.assertEqual(before, self.files())

    def test_no_private_configuration_analyses_or_reviewer_notes(self):
        self.put(config.PROFILE, {"marker": "private-provider-marker"})
        self.put("data/reelpreflight-watch-001.json", {"tracking": "private-tracking-marker"})
        self.put("data/validation.json", dict(synced=stamp(NOW), rows=[], extra="private-field-marker"))
        with database.session(self.root) as db:
            store.sync(db, {}, {})
            item = store.claim_candidates(db, 1)[0]
            for reviewer in ("user", "codex"):
                store.review(db, item["id"], reviewer, "research", f"private-{reviewer}-marker",
                             revision=item["revision"])
            store.save_analysis(db, item["id"], "offline", "v1",
                                result=dict(summary="private-analysis-marker", tags=[],
                                            scenario="", problem="", alternative="", payment=""))
        with patch.object(config, "load_provider", side_effect=AssertionError("provider access")):
            code, data = self.request()
        self.assertEqual(code, 200)
        self.assertNotIn("private-", json.dumps(data))
        self.assertFalse({"ai", "running", "counts", "last_run"}.intersection(data))
        self.assertEqual(data["reviews"], [dict(date=DAY, decision="继续观察", coverage="测试", items=[])])

    def test_unrecognized_routes_cannot_select_a_file(self):
        with patch.object(snapshot, "workspace", side_effect=AssertionError("unexpected handler")):
            for suffix in ("/", "/data/ai-provider.json", "/../../data/radar.sqlite",
                           "/%2e%2e%2fdata", "?file=data/validation.json", "?date=" + DAY):
                with self.subTest(suffix=suffix):
                    code, error = self.request("/api/workspace" + suffix)
                    self.assertEqual(code, 404)
                    self.assertEqual(set(error), {"error"})

    def test_operational_status_and_research_have_distinct_fields(self):
        provider = config.Provider("custom", "mock-model", "https://private-host.invalid/api")
        with patch.object(config, "load_provider", return_value=provider):
            code, status = self.request("/api/status")
        self.assertEqual(code, 200)
        self.assertEqual(status["ai"]["model"], "mock-model")
        self.assertNotIn("private-host", json.dumps(status))
        self.assertIs(status["sources"][0]["ok"], False)
        self.assertNotIn("detail", status["sources"][0])
        code, data = self.request()
        self.assertEqual(code, 200)
        self.assertEqual(data["sources"][0]["source"], status["sources"][0]["source"])
        self.assertIs(type(data["sources"][0]["ok"]), int)
        self.assertEqual(data["sources"][0]["ok"], 0)
        self.assertEqual(data["sources"][0]["detail"], "source failure")
        self.assertNotIn("ai", data)

    def test_broken_daily_is_isolated_and_never_replaces_good_exports(self):
        write(self.root / "dashboard.html.in", "__DATA__")
        with database.session(self.root) as db, redirect_stdout(StringIO()):
            self.assertEqual(snapshot.render(db, NOW, self.root, finalize=True), [])
        for day, invalid in [("2020-01-02", "private-marker"), ("2020-01-01", '{"items":[{}]}')]:
            write(self.root / "reviews" / (day + ".json"), invalid)
        before = self.files()
        for query in ("", "?domain=all", "?domain=视频与剪辑"):
            code, data = self.request("/api/workspace" + query)
            self.assertEqual(code, 200)
            self.assertEqual(data["skipped_reviews"], ["2020-01-02", "2020-01-01"])
            self.assertNotIn("private-marker", json.dumps(data))
            self.assertEqual(len(data["leads"]), 2)
            if not query:
                self.assertEqual([r["date"] for r in data["reviews"]], [DAY])
        with database.session(self.root) as db:
            self.assertEqual(snapshot.render(db, NOW, self.root, finalize=True),
                             ["2020-01-02", "2020-01-01"])
        self.assertEqual(self.files(), before)
        write(self.root / "reviews" / (DAY + ".json"), '[]')
        code, data = self.request()
        self.assertEqual(code, 200)
        self.assertEqual(data["skipped_reviews"][0], DAY)
        self.assertEqual(data["reviews"], [])

    def test_old_receipts_remain_readable_before_the_first_upgraded_start(self):
        with database.session(self.root) as db:
            db.execute("DROP TABLE run_scopes")
        code, status = self.request("/api/status")
        self.assertEqual(code, 200)
        self.assertIsNone(status["sources"][0]["domain"])
        self.assertEqual(self.request("/api/workspace?domain=视频与剪辑")[1]["sources"], [])
        database.initialize(self.root)
        self.assertEqual(self.request()[1]["sources"][0]["detail"], "source failure")

    def test_scoped_attempt_and_last_success_do_not_mix_domains(self):
        def query(domain):
            code, data = self.request("/api/workspace?domain=" + domain)
            self.assertEqual(code, 200)
            return data["sources"]

        video, docs = "视频与剪辑", "文档与数据"
        # The old rows in setUp have no recorded scope.
        self.assertEqual(query(video), [])
        first = NOW - timedelta(days=2)
        failed = NOW - timedelta(hours=30)
        with database.session(self.root) as db:
            feeds.store(db, "GitHub", [], first, first, "ok", domain=video)
            def offline(_, *, domain):
                raise TimeoutError
            with patch.object(feeds, "SOURCES", {"GitHub": offline}):
                self.assertEqual(feeds.collect(db, failed, 1, domain=video), 1)
            feeds.store(db, "GitHub", [], first, NOW, "ok", domain=docs)
        attempt, = query(video)
        self.assertEqual((attempt["domain"], attempt["started"], attempt["ok"], attempt["last_success"]),
                         (video, stamp(failed), 0, stamp(first)))
        self.assertEqual(query(docs), query("all"))
        self.assertEqual(query(docs)[0]["last_success"], stamp(NOW))
        self.assertEqual(self.request("/api/status")[1]["sources"][0]["domain"], docs)
        with database.session(self.root) as db:
            feeds.store(db, "GitHub", [], first, NOW, "all", domain="all")
        self.assertEqual(query(video)[0]["domain"], "all")
        self.assertEqual(query("未分类"), [])

    def test_bad_archive_returns_generic_service_error(self):
        for filename, body in (
            ("intel/needs/" + DAY + ".jsonl", '["private-marker"]'),
            ("intel/reelpreflight.json", '[{"url":"file:///private-marker"}]'),
            ("data/scout/" + DAY + ".json", "[]"),
        ):
            with self.subTest(filename=filename):
                path = self.root / filename
                original = path.read_text()
                try:
                    write(path, body)
                    code, error = self.request()
                    self.assertEqual(code, 503)
                    self.assertEqual(set(error), {"error"})
                    self.assertNotIn("private-marker", error["error"])
                    self.assertNotIn(str(self.root), error["error"])
                    self.assertEqual(path.read_text(), body)
                finally:
                    write(path, original)
        self.assertEqual(self.request()[0], 200)
