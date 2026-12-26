"""Exercise the real local API and pipeline without live sources, accounts or user data."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from urllib.parse import quote

import validation
from backend import config, database, pipeline, store
from backend.ai import deepseek
from backend.collectors import feeds, reddit_replies
from backend.common import ROOT, TZ, UTC, stamp, write
from backend.web.server import Dashboard, ThreadingHTTPServer
from tests.test_ai import FACTS, completion


@contextmanager
def sandbox():
    with TemporaryDirectory(prefix="radar-test-") as folder:
        root = Path(folder)
        database.initialize(root)
        (root / "frontend").mkdir()
        for name in ("legacy", "dist"):
            (root / "frontend" / name).symlink_to(ROOT / "frontend" / name, target_is_directory=True)
        now = datetime.now(UTC)
        day = now.astimezone(TZ).date().isoformat()
        issue = ("https://github.com/example/video/issues/1", stamp(now - timedelta(hours=2)),
                 "ComfyUI batch video export", "Our video export overwrote a file.", "open")
        post = "https://www.reddit.com/r/example/comments/abc123/batch/"
        comments = "https://www.reddit.com/r/example/comments/abc123/comment/"
        write(root / "data/reelpreflight-watch-001.json", json.dumps(dict(
            id="001", topic="虚构讨论 · 批量导出检查", posted_day_bjt=day, comment_url=comments+"start/",
            parent_url=comments+"parent/", checks=[], seen_reply_urls=[])))
        def fake_replies(link):
            if link == "https://www.reddit.com/r/example/comments/own1/":
                return dict(status="ok", replies=[dict(
                    url=link+"comment/direct1/", parent_url="", kind="direct", posted_at=stamp(now))])
            branch = link.rstrip("/").rsplit("/", 1)[0]
            return dict(status="ok", replies=[dict(
                url=branch+"/reply01/", parent_url=link, kind="direct", posted_at=stamp(now),
                summary="测试摘要 · 目前用表格核对。", impact="需要验证脚本是否足够。",
                draft="How did you check your last batch?")])
        write(root / "intel/reelpreflight.json", json.dumps([
            dict(date=day, topic="批量生成", note="虚构的批量生成案例", url=post,
                 question="How did you check the exported clips?", focus=True)]))
        write(root / "reviews" / (day + ".json"), json.dumps(
            dict(decision="观察批量导出", coverage="虚构案例", items=[])))
        cache = root / "data/validation.json"
        write(cache, json.dumps(dict(synced=stamp(now - timedelta(hours=1)), rows=[])))

        def fake_sync():
            row = dict.fromkeys(validation.COUNTS, 0)
            row.update(day=day, channel="reddit", visits=12, started=4, finished=3, signups=1)
            data = validation.validate(dict(synced=stamp(now), rows=[row]))
            write(cache, json.dumps(data))
            return data

        model = config.Provider("custom", "test-model", "https://example.invalid/v1", "test-only")
        with patch.object(feeds, "SOURCES", {"GitHub": lambda start, domain: ([issue], "fixture")}), \
                patch.object(reddit_replies, "fetch_replies", side_effect=fake_replies), \
                patch.object(feeds, "refresh_scout", return_value=dict(problems=[], sampled=0, checked=0)), \
                patch.object(config, "load_provider", return_value=model), \
                patch.object(deepseek, "_post", return_value=(200, None, completion())) as upstream, \
                patch.object(validation, "sync", side_effect=fake_sync), \
                ThreadingHTTPServer(("127.0.0.1", 0), Dashboard) as server:
            server.root = root
            yield server, upstream


class WorkflowTest(unittest.TestCase):
    def request(self, path, data=None, expected=200):
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "Content-Type": "application/json",
                   "X-Radar": "collect"}
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=5)) as conn:
            if data is None:
                conn.request("GET", path)
            else:
                conn.request("POST", path, data if isinstance(data, bytes) else json.dumps(data), headers)
            with conn.getresponse() as response:
                self.assertEqual(response.status, expected, path)
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                return json.load(response)

    def job(self, action, **options):
        receipt = self.request("/api/run", {"action": action, **options}, 202)
        deadline = monotonic() + 5
        while self.request("/api/status")["running"]:
            self.assertLess(monotonic(), deadline)
            sleep(.01)
        latest = self.request("/api/runs")["items"][0]
        self.assertEqual(latest["id"], receipt["id"])
        self.assertEqual(latest["status"], "ok", latest)
        return latest

    def test_manual_collection_scope_does_not_change_next_automatic_run(self):
        with sandbox() as (server, upstream):
            self.port = server.server_port
            focus = server.root / "data/focus.json"
            original = '{"domain":"视频与剪辑"}'
            write(focus, original)
            calls = []

            def mixed(start, *, domain):
                calls.append(domain)
                when = stamp(start + timedelta(hours=1))
                return [(f"https://github.com/example/demo/issues/{i}", when, title, "", "open")
                        for i, title in enumerate(("PDF export", "Video export", "Audio export"), 1)], "fixture"

            thread = Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            try:
                with patch.object(feeds, "SOURCES", {"GitHub": mixed}):
                    manual = self.job("collect", domain="文档与数据")
                    self.assertIn("文档与数据", manual["summary"])
                    self.assertEqual(self.request("/api/status")["focus_domain"], "视频与剪辑")
                    self.assertEqual(self.request("/api/observations?ai=ready")["items"][0]["title"], "PDF export")
                    self.request("/api/run", dict(action="collect", domain="all"), 429)
                    automated = pipeline.execute("collect", server.root)
                    self.assertIn("视频与剪辑", automated["summary"])
                    self.assertEqual(self.request("/api/observations?ai=pending")["items"][0]["title"], "Audio export")
                    server.next_run = 0
                    self.assertIn("全部领域", self.job("collect", domain="all")["summary"])
                    self.assertEqual(self.request("/api/status")["counts"]["ready"], 3)
                    self.assertEqual(calls, ["文档与数据", "视频与剪辑", "all"])
                    self.assertEqual([c.kwargs["domain"] for c in feeds.refresh_scout.call_args_list], calls)
                    self.assertEqual(upstream.call_count, 3)
                    self.assertEqual(focus.read_text(), original)
            finally:
                server.shutdown()
                thread.join()

    def test_workspace_domain_move_and_reset(self):
        with sandbox() as (server, upstream):
            self.port = server.server_port
            thread = Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            try:
                self.job("collect")
                first = self.request("/api/observations")["items"][0]
                base = f"/api/observations/{first['id']}/domain"
                scope = "?domain=" + quote("文档与数据")
                data = self.request("/api/workspace" + scope)
                self.assertFalse(data["leads"])
                self.assertFalse(data["cases"])
                self.assertIsNone(data["validation"])
                self.assertIn("experiment_domains", self.request("/api/workspace?domain=all"))
                self.request("/api/workspace?domain=no-such", expected=400)
                self.request("/api/workspace?domain=all&domain=all", expected=400)
                fields = dict(domain="文档与数据", revision=first["revision"], domain_version=first["domain_version"])
                self.request(base, dict(fields, revision=9999), 409)
                self.request(base, dict(fields, extra="bad"), 400)
                self.request(base, dict(fields, domain="all"), 400)
                changed = self.request(base, fields)
                self.assertEqual(changed["domain_source"], "manual")
                self.request(base, dict(fields, domain=""), 409)
                queue = self.request("/api/observations" + scope)
                self.assertEqual(queue["total"], 1)
                self.assertEqual(queue["stage_counts"]["total"], 1)
                self.assertEqual(self.request("/api/status")["domain_counts"]["文档与数据"], 1)
                self.assertEqual(self.request("/api/workspace"+scope)["leads"][0]["url"], first["url"])
                restored = self.request(base, dict(fields, domain="", domain_version=changed["domain_version"]))
                self.assertEqual(restored["domain_source"], "auto")
                self.assertEqual(restored["domain"], first["domain"])
                self.assertEqual(first["analysis"], restored["analysis"])
                upstream.assert_called_once()
            finally:
                server.shutdown()
                thread.join()

    def test_post_registration_and_reply_alert(self):
        with sandbox() as (server, _):
            self.port = server.server_port
            thread = Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            try:
                today = self.request("/api/replies")["today"]
                url = "https://www.reddit.com/r/example/comments/own1/"
                entry = dict(action="add_post", topic="检查虚构镜头", url=url+"a_post/?ref=demo",
                             domain="视频与剪辑", day=today, until=today)
                result = self.request("/api/replies", entry)
                post, = [t for t in result["threads"] if t["kind"] == "post"]
                self.assertEqual(post["post_url"], url)
                self.assertFalse(post["checks"])
                self.request("/api/replies", entry, 409)
                result = self.request("/api/replies", dict(action="check", id=post["id"]))
                key, = result["unread_keys"]
                self.assertEqual(self.request("/api/replies/summary")["unread_keys"], [key])
                handoff, = [r for r in self.request("/api/outreach")["tracked"] if r["post"] == url]
                self.assertEqual((handoff["kind"], handoff["answered"]), ("post", True))
                self.request("/api/replies", dict(action="read", id=post["id"], keys=[key]))
                self.assertEqual(self.request("/api/replies/summary")["unread_keys"], [])
            finally:
                server.shutdown()
                thread.join()

    def test_collect_analyze_review_and_validate(self):
        with sandbox() as (server, upstream):
            self.port = server.server_port
            thread = Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            try:
                self.assertEqual(self.request("/health")["api"], 13)
                self.assertEqual(self.request("/api/repo-cases")["items"], [])
                self.request("/api/repo-cases", {"action": "flag", "id": 404}, 404)
                self.assertEqual(self.request("/api/outreach")["tracked"][0]["id"], "001")
                self.assertEqual(self.request("/api/replies/summary")["unread_keys"], [])
                check = dict(action="check", id="001")
                result = self.request("/api/replies", check)
                self.request("/api/replies", check, 429)
                key, = result["unread_keys"]
                self.assertEqual(self.request("/api/replies/summary")["unread_keys"], [key])
                self.request("/api/replies", dict(action="read", id="001", keys=[key]))
                self.assertEqual(self.request("/api/replies/summary")["unread_keys"], [])
                self.request("/data/reelpreflight-watch-001.json", expected=404)
                self.assertEqual(self.request("/api/workspace")["leads"], [])
                self.assertEqual(self.request("/api/observations")["total"], 0)
                self.job("collect")
                self.request("/api/run", {"action": "collect"}, 429)
                query = self.request("/api/observations?ai=ready&q=batch")
                self.assertEqual(query["total"], 1)
                item = query["items"][0]
                match = self.request("/api/observations?stage=all&source=GitHub&domain=%E8%A7%86%E9%A2%91%E4%B8%8E%E5%89%AA%E8%BE%91&ai=all&q=&size=10&page=1")
                self.assertEqual(match["items"][0]["intro_zh"], FACTS["summary"])
                self.assertEqual(item["analysis"]["summary"], FACTS["summary"])
                url = f"/api/observations/{item['id']}"
                note = dict(stage="watch", note="isolated-note", revision=item["revision"])
                self.request(url + "/review", note)
                self.assertEqual(self.request(url)["reviews"]["user"]["note"], note["note"])
                self.job("analyze")
                upstream.assert_called_once()
                prompt = json.loads(upstream.call_args.args[0])["messages"][1]["content"]
                self.assertEqual(set(json.loads(prompt)), {"source", "kind", "title", "excerpt"})
                self.assertEqual(self.request("/api/status")["counts"]["watch"], 1)
                self.assertEqual(self.request("/validation")["snapshot"]["rows"], [])
                synced = self.request("/validation", b"")
                self.assertEqual(synced["snapshot"]["rows"][0]["visits"], 12)
                self.assertEqual(self.request("/validation"), synced)
                self.request("/validation", b"", 429)
                data = self.request("/api/workspace")
                self.assertEqual(data["validation"], synced["snapshot"])
                self.assertEqual(data["leads"][0]["url"], item["url"])
                self.assertTrue(data["outreach"])
                self.assertNotIn(note["note"], json.dumps(data))
                self.assertFalse((server.root / "reports/aliyun/index.html").exists())
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    if sys.argv[1:] == ["--browser"]:
        if not (ROOT / "frontend/dist/index.html").is_file():
            raise SystemExit("请先在 frontend 目录运行 pnpm build")
        def disabled_forum(*args, **kwargs):
            raise AssertionError("browser tests must not run a network job")

        with sandbox() as (server, _), patch.dict(feeds.SOURCES, {"Shotcut": disabled_forum}):
            now = datetime.now(TZ)
            day = now.date().isoformat()
            with database.session(server.root) as db:
                row = ("https://forum.shotcut.org/t/123", stamp(now-timedelta(hours=1)),
                       "Synthetic subtitle export issue", "How can I keep the timing?", "")
                feeds.store(db, "Shotcut", [row], now-timedelta(days=1), now,
                            "RSS 单页 · 检查 30 条 · 异常 0 条", domain="视频与剪辑")
                store.sync(db, {}, {})
            write(server.root / f"data/scout/{day}.json", json.dumps(dict(repos=[
                dict(id=101, name="demo/clip", day=day, pool="高星", created=day, language="Go",
                     intro="Video export for teams", stars=1380, forks=37, license="MIT")])))
            write(server.root / "intel/repo-zh.json", json.dumps({"101":{"summary":"团队批量视频导出"}}))
            write(server.root / "data/outreach-picks.json", json.dumps([
                dict(topic="虚构讨论 · 导出", context="模拟用户在讨论批量导出",
                     target="https://www.reddit.com/r/example/comments/new1/comment/demo1/",
                     draft="How did you handle the last batch?", checked_at=now.isoformat())]))
            print(f"http://127.0.0.1:{server.server_port}/app/#review", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    else:
        unittest.main()
