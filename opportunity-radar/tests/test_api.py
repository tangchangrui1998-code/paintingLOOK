"""Local HTTP contracts using in-memory requests or a disposable loopback server."""
from contextlib import closing
from email.message import Message
from http.client import HTTPConnection
from io import BytesIO
import json
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch, sentinel

from backend import database, pipeline, store
from backend.common import run_lock
from backend.web import api
from backend.web.server import Dashboard, ThreadingHTTPServer
from tests.test_pipeline import EXTRACT, Fixture


class RunContractTest(TestCase):
    def test_disconnected_client_closes_response_without_masking_other_errors(self):
        for boundary, exception in (("end_headers", BrokenPipeError), ("write", ConnectionResetError)):
            with self.subTest(boundary=boundary):
                request = Mock(path="/api/overview", close_connection=False)
                output = request.end_headers if boundary == "end_headers" else request.wfile.write
                output.side_effect = exception
                Dashboard.send(request, 200, {})
                self.assertTrue(request.close_connection)
                output.assert_called_once()
        request = Mock(path="/api/overview")
        request.wfile.write.side_effect = OSError("unexpected")
        with self.assertRaises(OSError):
            Dashboard.send(request, 200, {})

    def post(self, **fields):
        body = json.dumps(fields, ensure_ascii=False).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(body))
        request = SimpleNamespace(path="/api/run", rfile=BytesIO(body), headers=headers,
                                  server=SimpleNamespace())
        return api.post(request, sentinel.root)

    def test_manual_collection_passes_one_off_domain_and_preserves_legacy_default(self):
        for fields in ({"domain": "文档与数据"}, {"domain": "all"}, {}):
            with self.subTest(fields=fields), patch.object(pipeline, "start", return_value=7) as start:
                self.assertEqual(self.post(action="collect", **fields), (202, {"id": 7}))
                start.assert_called_once()
                self.assertEqual(start.call_args.args, ("collect", sentinel.root))
                self.assertEqual(start.call_args.kwargs.get("domain"), fields.get("domain"))

    def test_invalid_collection_scopes_never_start_a_task(self):
        invalid = [dict(action="collect", domain=value)
                   for value in (None, "", "未分类", "unknown", True, 1, ["all"], {})]
        invalid.extend([dict(action="collect", domain="all", extra=True),
                        dict(action="analyze", domain="视频与剪辑")])
        with patch.object(pipeline, "start") as start, patch.object(api.ai, "configured", return_value=True):
            for fields in invalid:
                with self.subTest(fields=fields):
                    self.assertEqual(self.post(**fields)[0], 400)
            start.assert_not_called()


class ApiTest(Fixture):
    def setUp(self):
        super().setUp()
        self.run_job()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Dashboard)
        server.root = self.root
        self.port = server.server_port
        self.headers = {"Content-Type": "application/json", "X-Radar": "collect",
                        "Origin": f"http://127.0.0.1:{self.port}"}
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Thread(target=server.serve_forever, args=(.02,), daemon=True).start()

    def request(self, path, data=None, **headers):
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=3)) as conn:
            if data is None:
                conn.request("GET", path, headers=headers)
            else:
                raw = data if isinstance(data, bytes) else json.dumps(data).encode()
                conn.request("POST", path, raw, {**self.headers, **headers})
            with conn.getresponse() as response:
                raw = response.read()
                if response.getheader("Content-Type").startswith("application/json"):
                    raw = json.loads(raw)
                return response.status, raw

    def test_review_round_trip_and_isolation(self):
        status = self.request("/api/status")[1]
        self.assertFalse(status["ai"]["configured"])
        self.assertTrue(status["ai"]["draft"])
        self.assertTrue(status["ai"]["requires_https"])
        self.assertEqual(status["ai"]["provider"], "custom")
        self.assertNotIn("example.invalid", json.dumps(status))
        self.assertEqual(status["counts"]["total"], 2)
        data = self.request("/api/observations?stage=pending&size=1&ai=pending&q=batch")[1]
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["sources"], ["GitHub"])
        item = data["items"][0]
        url = f"/api/observations/{item['id']}"
        self.assertEqual(self.request(url), (200, item))
        with database.session(self.root) as db:
            store.review(db, item["id"], "codex", "watch", "check frequency")
        note = dict(stage="research", note="核实失败原因", revision=item["revision"])
        code, saved = self.request(url + "/review", note)
        self.assertEqual(code, 200)
        self.assertEqual(saved["reviews"]["user"]["note"], note["note"])
        self.assertEqual(saved["reviews"]["codex"]["stage"], "watch")
        self.assertEqual(self.request("/api/observations?stage=research")[1]["items"], [saved])
        with database.session(self.root) as db, db:
            db.execute("UPDATE leads SET title='changed'")
        self.run_job("index")
        self.assertEqual(self.request(url + "/review", note)[0], 409)
        latest = self.request(url)[1]
        self.assertGreater(latest["revision"], saved["revision"])
        self.assertEqual(latest["reviews"], saved["reviews"])
        self.assertEqual(self.request("/api/observations/999/review", note)[0], 404)

    def test_two_windows_cannot_replace_each_others_review_or_domain(self):
        url = "/api/observations/1"
        first = self.request(url)[1]
        decision = dict(revision=first["revision"], stage="research", note="a",
                        review_version=first["review_version"])
        domain = dict(revision=first["revision"], domain="文档与数据", domain_version=first["domain_version"])
        for key, endpoint, body in (("review_version", "/review", decision), ("domain_version", "/domain", domain)):
            for invalid in (None, True, -1, 1.0):
                self.assertEqual(self.request(url+endpoint, {**body, key:invalid})[0], 400)
        with database.session(self.root) as db:
            store.review(db, 1, "codex", "ignored", "independent")
        saved = self.request(url+"/review", decision)[1]
        self.assertEqual(saved["reviews"]["codex"]["note"], "independent")
        self.assertGreater(saved["review_version"], first["review_version"])
        self.assertEqual(self.request(url+"/review", dict(decision, stage="ignored", note="b"))[0], 409)
        self.assertEqual(self.request(url+"/review", dict(revision=first["revision"], stage="ignored", note=""))[0], 409)
        changed = self.request(url+"/domain", domain)[1]
        self.assertGreater(changed["domain_version"], first["domain_version"])
        self.assertEqual(self.request(url+"/domain", dict(domain, domain=""))[0], 409)
        self.assertEqual(self.request(url+"/domain", dict(domain="", revision=first["revision"]))[0], 409)
        self.assertEqual(self.request(url)[1], changed)
        self.assertEqual(changed["reviews"]["user"]["note"], "a")
        self.assertEqual(self.request(url+"/review", dict(decision, note="resolved",
                         review_version=saved["review_version"]))[0], 200)
        self.assertEqual(self.request(url+"/domain", dict(domain, domain="", domain_version=changed["domain_version"]))[0], 200)
        self.assertEqual(self.request(url+"/domain", domain)[0], 409)

    def test_invalid_and_foreign_requests(self):
        url = "/api/observations/1/review"
        note = dict(stage="watch", note="test", revision=1)
        for headers in [{"Host": "elsewhere.invalid"}, {"Origin": "https://elsewhere.invalid"},
                        {"X-Radar": ""}, {"Transfer-Encoding": "chunked"}]:
            self.assertEqual(self.request(url, note, **headers)[0], 403)
        for body in (b"[]", b"invalid", b'{"stage":"ignored","stage":"watch","note":"","revision":1}',
                     {**note, "reviewer": "codex"}, {**note, "note": "a" * 25000},
                     {**note, "stage": "invalid"}, {**note, "revision": None}):
            self.assertEqual(self.request(url, body)[0], 400)
        self.assertEqual(self.request(url, note, **{"Content-Type": "text/plain"})[0], 400)
        self.assertEqual(self.request("/api/run", {"action": "render"})[0], 400)
        self.assertEqual(self.request("/api/run", {"action": "analyze"})[0], 409)
        self.assertEqual(self.request("/api/observations/1")[1]["reviews"], {})
        for query in ("size=500", "page=-1", "ai=wrong", "page=1&page=1", "unknown=all"):
            self.assertEqual(self.request("/api/observations?" + query)[0], 400)

    def test_assets_are_allowlisted(self):
        dist = self.root / "frontend/dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("local")
        (dist / "assets/index-X.js").write_text("ok")
        self.assertEqual(self.request("/app/"), (200, b"local"))
        self.assertEqual(self.request("/app/assets/index-X.js"), (200, b"ok"))
        for path in ("/app/../../data/radar.sqlite", "/app/assets/../index.html",
                     "/app/assets/x.js.map", "/data/deepseek.key", "/api/other"):
            self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request("/api/status", Host="attacker.invalid")[0], 403)

    def wait_finished(self):
        deadline = monotonic() + 4
        while monotonic() < deadline:
            status = self.request("/api/status")[1]
            if not status["running"]:
                return status
            sleep(.02)
        self.fail("background job stalled")

    def test_async_run_and_process_lock(self):
        self.enable_fixture()
        gate = Event()
        self.addCleanup(gate.set)

        def delayed(item, *, provider):
            gate.wait(5)
            return EXTRACT

        self.model.side_effect = delayed
        with run_lock(self.root):
            self.assertEqual(self.request("/api/run", dict(action="analyze"))[0], 409)
        code, job = self.request("/api/run", dict(action="analyze"))
        self.assertEqual(code, 202)
        self.assertTrue(self.request("/api/status")[1]["running"])
        self.assertEqual(self.request("/api/run", dict(action="collect"))[0], 409)
        self.assertEqual(self.request("/api/observations/1/review",
                                      dict(stage="watch", note="ok", revision=1))[0], 200)
        gate.set()
        status = self.wait_finished()
        self.assertEqual(status["last_run"]["id"], job["id"])
        self.assertEqual(status["counts"]["ready"], 2)
        self.assertEqual(status["counts"]["watch"], 1)
        self.assertEqual(self.request("/api/runs")[1]["items"][0]["status"], "ok")

    def test_legacy_and_new_refresh_share_pipeline(self):
        code, result = self.request("/refresh", b"")
        self.assertEqual((code, result["added"]), (200, 0))
        self.assertEqual(self.wait_finished()["last_run"]["action"], "collect")
        self.assertEqual(self.request("/api/run", dict(action="collect"))[0], 429)
        self.model.assert_not_called()

    def test_model_settings_are_private_and_require_same_origin(self):
        self.enable_fixture()
        path = "/api/settings/model"
        body = dict(action="read")
        self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request(path, body, Origin="https://elsewhere.invalid")[0], 403)
        self.assertEqual(self.request(path, body, **{"X-Radar": ""})[0], 403)
        self.assertEqual(self.request(path, dict(body, key="unexpected"))[0], 400)
        code, data = self.request(path, body)
        self.assertEqual(code, 200)
        self.assertEqual(data["base_url"], self.provider.return_value.base_url)
        self.assertNotIn(self.provider.return_value.key, json.dumps(data))
        self.assertNotIn("base_url", self.request("/api/status")[1]["ai"])
        self.model.assert_not_called()

    def test_collection_settings_are_validated_and_locked(self):
        path = "/api/settings/collection"
        data = dict(domain="all", days=10, limit=1, sources=["GitHub"])
        options = dict(available=["GitHub"], domains=list(api.COLLECTION_DOMAINS))
        self.assertEqual(self.request(path)[1], dict(data, days=7, limit=50, **options))
        self.assertEqual(self.request(path, data, Origin="https://elsewhere.invalid")[0], 403)
        with run_lock(self.root):
            self.assertEqual(self.request(path, data)[0], 409)
        self.assertEqual(self.request(path, data), (200, dict(data, **options)))
        for changes in [dict(domain="未分类"), dict(domain=None), dict(days=0), dict(days=15), dict(days=True), dict(limit=0), dict(limit=2001),
                        dict(limit=5.0), dict(key="no"), dict(sources=[]), dict(sources="GitHub"),
                        dict(sources=["Other"]), dict(sources=["GitHub", "GitHub"]), dict(sources=[{}])]:
            self.assertEqual(self.request(path, dict(data, **changes))[0], 400, changes)
        self.assertEqual(self.request(path)[1], dict(data, **options))
        self.enable_fixture()
        self.assertEqual(self.request("/api/run", dict(action="analyze"))[0], 202)
        self.assertEqual(self.wait_finished()["counts"]["ready"], 1)

    def test_broken_settings_can_be_repaired_without_expanding_collection(self):
        path = "/api/settings/collection"
        (self.root / "data/focus.json").write_text("{")
        self.assertTrue(self.request(path)[1]["invalid"])
        self.assertEqual(self.request("/api/run", dict(action="collect"))[0], 409)
        self.run_job("index")
        code, data = self.request(path, dict(domain="视频与剪辑", days=1, limit=1, sources=["GitHub"]))
        self.assertEqual(code, 200)
        self.assertNotIn("invalid", data)
        self.assertEqual(self.request("/api/status")[1]["focus_domain"], "视频与剪辑")
        self.assertEqual(self.request("/api/run", dict(action="collect"))[0], 202)
        self.assertEqual(self.wait_finished()["last_run"]["status"], "ok")
