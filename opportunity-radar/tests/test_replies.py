"""Private reply inbox contract. All records and request bodies are synthetic."""
from datetime import datetime, timedelta
from email.message import Message
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend import database
from backend import watches
from backend.common import TZ, write
from backend.web import api


BASE = "https://www.reddit.com/r/sample/comments/abc123/comment/"
POST = "https://www.reddit.com/r/sample/comments/topic123/"
INBOX = "/api/replies"
SUMMARY = INBOX + "/summary"


class ReplyContractTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        database.initialize(self.root)
        self.server = SimpleNamespace(root=self.root)
        self.path = self.root / "data/reelpreflight-watch-001.json"
        self.now = datetime.now(TZ).replace(microsecond=0)
        offline = patch("socket.socket.connect", side_effect=AssertionError("unexpected network request"))
        offline.start()
        self.addCleanup(offline.stop)
        self.record = dict(id="001", topic="核对批量导出", parent_url=BASE + "parent1/",
                           comment_url=BASE + "test123/", posted_day_bjt=self.day(-2),
                           verified_at=self.at(-2), visibility="已核实", baseline="当时未见直接回复",
                           checks=[], seen_reply_urls=[], author="private-marker")
        self.store()

    def at(self, offset):
        return (self.now + timedelta(days=offset)).isoformat()

    def day(self, offset):
        return self.at(offset)[:10]

    def store(self):
        write(self.path, json.dumps(self.record, ensure_ascii=False))

    def get(self, path=INBOX):
        code, payload = api.get(self.root, path)
        self.assertEqual(code, 200)
        self.assertNotIn("private-marker", json.dumps(payload))
        return payload

    def post(self, expected=200, **fields):
        body = json.dumps(fields, ensure_ascii=False).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(body))
        req = SimpleNamespace(path=INBOX, rfile=BytesIO(body), headers=headers, server=self.server)
        code, payload = api.post(req, self.root)
        self.assertEqual(code, expected, fields.get("action"))
        self.assertNotIn("private-marker", json.dumps(payload))
        return payload

    def check(self, offset, *replies, status="ok"):
        return dict(day=self.day(offset), checked_at=self.at(offset), status=status,
                    summary="模拟检查", replies=list(replies), author="private-marker")

    def test_baseline_is_read_only_and_not_part_of_workspace(self):
        def files():
            return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.path.parent.iterdir()}
        before = files()
        data = self.get()
        self.assertEqual(data["invalid"], 0)
        thread, = data["threads"]
        self.assertEqual(thread["comment_url"], self.record["comment_url"])
        self.assertEqual(thread["parent_url"], self.record["parent_url"])
        self.assertTrue(thread["active"])
        self.assertFalse(thread["paused"])
        self.assertEqual(thread["replies"], [])
        self.assertEqual(thread["checks"], [])
        self.assertEqual(self.get(SUMMARY)["unread_keys"], [])
        self.assertEqual(files(), before)
        self.assertNotIn("test123", json.dumps(self.get("/api/workspace")))
        for extra in ("/", "?id=001", "/../data", "/summary?file=other"):
            self.assertEqual(api.get(self.root, INBOX + extra)[0], 404)

    def test_bad_record_and_symlink_do_not_hide_other_threads(self):
        bad = self.path.with_name("reelpreflight-watch-002.json")
        write(bad, "broken-private-marker")
        outside = self.root / "outside.json"
        write(outside, json.dumps(dict(self.record, id="003", comment_url=BASE + "other3/")))
        self.path.with_name("reelpreflight-watch-003.json").symlink_to(outside)
        data = self.get()
        self.assertEqual([t["id"] for t in data["threads"]], ["001"])
        self.assertEqual(data["invalid"], 2)
        self.assertEqual(self.get(SUMMARY)["invalid"], 2)
        self.assertEqual(bad.read_text(), "broken-private-marker")

    def test_seen_is_not_read_and_acknowledging_an_old_view_preserves_new_arrivals(self):
        first = dict(url=BASE + "first/", kind="direct", summary="先用表格", impact="存在替代",
                     draft="How long did it take?", author="private-marker")
        second = dict(url=BASE + "second/", kind="nested", summary="再查漏片", impact="", draft="")
        self.record.update(seen_reply_urls=[first["url"]], checks=[self.check(-1, first)])
        self.store()
        reply, = self.get()["threads"][0]["replies"]
        self.assertTrue(reply["unread"])
        self.assertEqual(reply["draft"], first["draft"])
        self.assertEqual(reply["impact"], first["impact"])
        summary = self.get(SUMMARY)
        self.assertEqual(summary["unread_keys"], [reply["key"]])
        self.assertNotIn("reddit", json.dumps(summary))
        self.assertNotIn("first", json.dumps(summary))
        # A second check finished while the browser was displaying only the first reply.
        self.record["checks"].append(self.check(0, first, second, status="partial"))
        self.record["seen_reply_urls"].append(second["url"])
        self.store()
        self.assertEqual(len(self.get(SUMMARY)["unread_keys"]), 2)
        ack = dict(action="read", id="001", keys=summary["unread_keys"])
        self.post(**ack)
        self.post(**ack)
        rows = self.get()["threads"][0]["replies"]
        self.assertEqual(len(rows), 2)
        by_url = {r["url"]: r for r in rows}
        self.assertFalse(by_url[first["url"]]["unread"])
        new = by_url[second["url"]]
        self.assertTrue(new["unread"])
        self.assertEqual(new["kind"], "nested")
        self.assertEqual(self.get(SUMMARY)["unread_keys"], [new["key"]])

    def test_unavailable_check_does_not_erase_previous_unread(self):
        link = BASE + "prior1/"
        prior = dict(url=link, kind="direct", summary="上次反馈", draft="", impact="")
        self.record.update(seen_reply_urls=[link], checks=[
            self.check(-1, prior), self.check(0, status="unavailable")])
        self.store()
        thread, = self.get()["threads"]
        self.assertIn("unavailable", [c["status"] for c in thread["checks"]])
        reply, = thread["replies"]
        self.assertEqual(reply["summary"], prior["summary"])
        self.assertEqual(self.get(SUMMARY)["unread_keys"], [reply["key"]])

    def test_same_day_check_preserves_verified_context_and_read_receipt(self):
        first = dict(url=BASE+"child/", kind="direct", summary="已有解决方法", impact="证据不足")
        self.assertEqual(watches.record(self.root, "001", dict(status="ok", replies=[first])), 1)
        keys = self.get(SUMMARY)["unread_keys"]
        self.post(action="read", id="001", keys=keys)
        again = dict(url=first["url"], kind="direct", parent_url=BASE+"test123/")
        new = dict(url=BASE+"next/", kind="nested", parent_url=first["url"])
        self.assertEqual(watches.record(self.root, "001", dict(status="partial", replies=[again, new])), 1)
        watches.record(self.root, "001", dict(status="unavailable", replies=[]))
        thread, = self.get()["threads"]
        self.assertEqual(len(thread["checks"]), 1)
        self.assertEqual(thread["checks"][0]["status"], "unavailable")
        self.assertEqual(len(thread["replies"]), 2)
        unread, = [r for r in thread["replies"] if r["unread"]]
        self.assertEqual(unread["url"], new["url"])
        old, = [r for r in thread["replies"] if not r["unread"]]
        self.assertEqual(old["summary"], first["summary"])
        self.assertEqual(old["impact"], first["impact"])

    def test_post_metadata_then_partial_review_then_failed_manual_check(self):
        post = self.post(**self.post_fields())["threads"][1]
        ident = post["id"]
        url = POST+"comment/child1/"
        stamp = self.now.replace(hour=8)
        partial = dict(url=POST+"title/CHILD1/?ref=private-marker", summary="用清单固定选片",
                       impact="已有脚本能满足这一步", draft="How do you check duration?")
        with patch.object(watches, "datetime", wraps=datetime) as clock:
            clock.now.return_value = stamp
            item = dict(url=url, kind="direct", posted_at=stamp.isoformat())
            self.assertEqual(watches.record(self.root, ident, dict(status="ok", replies=[item]), manual=True), 1)
            key, = self.get(SUMMARY)["unread_keys"]
            self.post(action="read", id=ident, keys=[key])
            clock.now.return_value = stamp + timedelta(minutes=5)
            report = dict(status="partial", summary="核实一条，另有评论未展开", replies=[partial])
            self.assertEqual(watches.record(self.root, ident, report), 0)
            self.assertEqual(watches.record(self.root, ident, report), 0)
            clock.now.return_value = stamp + timedelta(minutes=10)
            self.assertEqual(watches.record(self.root, ident, dict(status="unavailable", replies=[]),
                                            manual=True), 0)
            thread = self.get()["threads"][1]
            check, = thread["checks"]
            self.assertEqual((check["status"], check["source"], check["checked_at"]),
                             ("unavailable", "manual", clock.now.return_value.isoformat()))
            self.assertEqual((check["summary"], check["summary_source"], check["summary_at"]),
                             (report["summary"], "review", (stamp + timedelta(minutes=5)).isoformat()))
            reply, = thread["replies"]
            self.assertEqual((reply["url"], reply["kind"], reply["source"]), (url, "direct", "review"))
            self.assertEqual((reply["posted_at"], reply["detected"]), (stamp.isoformat(), stamp.isoformat()))
            for field in ("summary", "impact", "draft"):
                self.assertEqual(reply[field], partial[field])
            self.assertEqual((reply["key"], reply["unread"]), (key, False))
            self.assertEqual(self.get(SUMMARY)["unread_keys"], [])

    def test_cross_day_enrichment_and_repeated_metadata_preserve_first_details(self):
        url = BASE+"child/"
        first = dict(url=url, posted_at=self.at(-2))
        self.record["checks"] = [dict(self.check(-1, first), source="manual")]
        self.store()
        key, = self.get(SUMMARY)["unread_keys"]
        self.post(action="read", id="001", keys=[key])
        detail = dict(url=url, kind="direct", summary="已核实观点", draft="Which format?",
                      impact="先核实流程", posted_at=self.at(0))
        self.assertEqual(watches.record(self.root, "001", dict(status="ok", replies=[detail, detail])), 0)
        with patch.object(watches, "datetime", wraps=datetime) as clock:
            clock.now.return_value = self.now + timedelta(days=1)
            for row in (dict(url=url), dict(detail, draft="auto", impact="", summary="自动摘要")):
                self.assertEqual(watches.record(self.root, "001", dict(status="ok", replies=[row])), 0)
            thread, = self.get()["threads"]
            self.assertEqual(len(thread["checks"]), 3)
            reply, = thread["replies"]
            self.assertEqual((reply["key"], reply["unread"], reply["kind"]), (key, False, "direct"))
            self.assertEqual((reply["source"], reply["posted_at"], reply["detected"]),
                             ("review", self.at(-2), self.at(-1)))
            for field in ("summary", "impact", "draft"):
                self.assertEqual(reply[field], detail[field])
            stored = json.loads(self.path.read_text())
            self.assertEqual(stored["seen_reply_urls"], [url])
            self.assertEqual(stored["checks"][-1]["replies"], [])
            self.assertEqual(self.get(SUMMARY)["unread_keys"], [])

    def test_legacy_same_day_source_and_detection_survive_metadata_refresh(self):
        first = dict(url=BASE+"child/", kind="direct", summary="保留已核实内容")
        original = self.check(0, first)
        self.record["checks"] = [original]
        self.store()
        with patch.object(watches, "datetime", wraps=datetime) as clock:
            clock.now.return_value = self.now.replace(hour=23, minute=59, second=59)
            watches.record(self.root, "001", dict(status="partial", replies=[dict(url=first["url"])]),
                           manual=True)
            thread, = self.get()["threads"]
            check, = thread["checks"]
            self.assertEqual((check["source"], check["summary_source"]), ("manual", "review"))
            self.assertEqual(check["summary_at"], original["checked_at"])
            reply, = thread["replies"]
            self.assertEqual((reply["source"], reply["detected"], reply["kind"]),
                             ("review", original["checked_at"], "direct"))
            self.assertTrue(reply["unread"])

    def test_scheduled_scan_can_finish_reviewing_known_replies_after_lock(self):
        url = BASE+"child/"
        capture = dict(status="locked", replies=[dict(url=url, kind="direct")])
        with patch.object(watches.reddit_replies, "fetch_replies", return_value=capture) as fetch:
            watches.check(self.root, "001", manual=False)
            with self.assertRaises(ValueError):
                watches.check(self.root, "001", manual=False)
            fetch.assert_called_once_with(self.record["comment_url"])
        thread, = self.get()["threads"]
        self.assertFalse(thread["active"])
        self.assertEqual(thread["checks"][0]["source"], "review")
        key, = self.get(SUMMARY)["unread_keys"]
        self.post(action="read", id="001", keys=[key])
        report = dict(status="partial", replies=[dict(url=url, summary="已锁定前的反馈")])
        before = self.path.read_bytes()
        for extra in (dict(replies=[]), dict(replies=[*report["replies"], dict(url=BASE+"other/")]),
                      dict(status="deleted"), dict(status="unavailable")):
            with self.assertRaises(ValueError):
                watches.record(self.root, "001", dict(report, **extra))
        with self.assertRaises(ValueError):
            watches.record(self.root, "001", report, manual=True)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(watches.record(self.root, "001", report), 0)
        thread, = self.get()["threads"]
        self.assertFalse(thread["active"])
        self.assertEqual(thread["checks"][0]["status"], "locked")
        reply, = thread["replies"]
        self.assertEqual((reply["key"], reply["summary"], reply["unread"]), (key, "已锁定前的反馈", False))

    def test_review_of_previous_links_still_respects_pause_expiry_and_deletion(self):
        item = dict(url=BASE+"child/", kind="direct")
        report = dict(status="ok", replies=[dict(item, summary="不应写入")])
        for paused, offset, status in ((True, 5, "locked"), (False, -1, "locked"), (False, 5, "deleted")):
            self.record.update(paused=paused, until=self.day(offset),
                               checks=[self.check(-1, item, status=status)])
            self.store()
            before = self.path.read_bytes()
            with self.assertRaises(ValueError):
                watches.record(self.root, "001", report)
            self.assertEqual(self.path.read_bytes(), before)

    def test_check_rejects_cross_post_and_cannot_overwrite_paused_discussion(self):
        other = dict(url=BASE.replace("abc123", "wrong")+"child/", kind="direct")
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            watches.record(self.root, "001", dict(status="ok", replies=[other]))
        self.assertEqual(self.path.read_bytes(), before)
        self.post(action="pause", id="001", paused=True)
        with self.assertRaises(ValueError):
            watches.record(self.root, "001", dict(status="ok", replies=[]))
        self.assertEqual(self.get()["threads"][0]["checks"], [])

    def test_add_continue_pause_and_extend(self):
        fields = dict(action="add", topic="验证交付清单", url=BASE + "new123/",
                      day=self.day(0), until=self.day(7))
        data = self.post(**fields)
        self.assertEqual(len(data["threads"]), 2)
        added, = [t for t in data["threads"] if t["id"] != "001"]
        self.post(409, **fields)
        follow = dict(action="continue", id=added["id"], url=BASE + "again123/",
                      day=self.day(0), note="我追问了核对时间")
        self.post(**follow)
        result = self.get()
        added, = [t for t in result["threads"] if t["id"] != "001"]
        self.assertTrue(any(r["url"] == follow["url"] for r in added["mine"]))
        self.assertEqual(self.get(SUMMARY)["unread_keys"], [])
        self.post(action="pause", id="001", paused=True)
        paused = next(t for t in self.get()["threads"] if t["id"] == "001")
        self.assertTrue(paused["paused"])
        self.assertFalse(paused["active"])
        self.post(action="pause", id="001", paused=False)
        self.post(action="extend", id="001", until=self.day(10))
        resumed = next(t for t in self.get()["threads"] if t["id"] == "001")
        self.assertTrue(resumed["active"])
        self.assertEqual(resumed["until"], self.day(10))

    def post_fields(self):
        return dict(action="add_post", topic="我的模拟帖子", domain="文档与数据",
                    url=POST, day=self.day(0), until=self.day(7))

    def test_draft_binding_survives_notebook_failure_and_prevents_duplicate_posts(self):
        fields = dict(self.post_fields(), draft_id="draft-abc")
        for invalid in ("", "../record", "x" * 161, 1):
            self.post(400, **dict(fields, draft_id=invalid))
        self.post(**fields)
        first, second = self.get()["threads"]
        self.assertEqual(second["draft_id"], "draft-abc")
        self.post(409, **dict(fields, url=POST.replace("topic123", "other")))
        self.post(409, **dict(fields, draft_id="another-draft"))
        self.assertEqual(self.get()["threads"], [first, second])
        self.assertNotIn("draft-abc", json.dumps(self.get(SUMMARY)))

    def test_existing_post_can_be_linked_explicitly_but_not_reassigned(self):
        old, post = self.post(**self.post_fields())["threads"]
        bind = dict(action="link_post", id=post["id"], url=POST, domain=post["domain"], draft_id="shot-list")
        for wrong in (dict(id=old["id"]), dict(domain="视频与剪辑"), dict(url=POST.replace("topic123","other"))):
            self.post(400, **dict(bind, **wrong))
        self.post(**bind)
        self.post(**bind)
        self.post(409, **dict(bind, draft_id="another-draft"))
        self.assertEqual(self.get()["threads"][1], dict(post, draft_id="shot-list"))

    def test_continuing_expired_threads_needs_opt_in_and_respects_paused_or_closed(self):
        follow = dict(action="continue", id="001", day=self.day(0), url=BASE+"more/", note="追问")
        self.record["until"] = self.day(-1)
        self.store()
        thread, = self.post(**follow)["threads"]
        self.assertFalse(thread["active"])
        self.assertEqual(len(thread["mine"]), 1)
        extend = dict(follow, url=BASE+"more2/", until=self.day(7))
        self.post(400, **dict(extend, until=self.day(-1)))
        self.post(action="pause", id="001", paused=True)
        self.post(400, **extend)
        self.assertEqual(len(self.get()["threads"][0]["mine"]), 1)
        self.post(action="pause", id="001", paused=False)
        resumed, = self.post(**extend)["threads"]
        self.assertTrue(resumed["active"])
        self.assertEqual((resumed["until"], len(resumed["mine"])), (self.day(7), 2))
        self.record["checks"] = [self.check(-1, status="locked")]
        self.store()
        self.post(400, **extend)
        self.assertFalse(self.get()["threads"][0]["mine"])

    def test_post_root_is_distinct_and_never_exposes_share_metadata(self):
        fields = self.post_fields()
        shared = "https://old.reddit.com/r/Sample/comments/Topic123/a_title-1/?ref=private-marker#private-marker"
        before = self.path.read_bytes()
        old, new = self.post(**dict(fields, url=shared))["threads"]
        self.assertEqual((old["kind"], new["kind"]), ("comment", "post"))
        self.assertEqual((new["comment_url"], new["post_url"], new["parent_url"]), (POST, POST, ""))
        self.assertTrue(new["active"])
        self.assertEqual(new["domain"], fields["domain"])
        self.assertNotIn("private-marker", self.path.with_name("reelpreflight-watch-002.json").read_text())
        self.assertNotIn("topic123", json.dumps(self.get("/api/workspace")))
        for url in (POST, POST[:-1], POST.replace("www.", "m.") + "slug", POST.replace("www.", "")):
            self.post(409, **dict(fields, url=url))
        self.post(409, **dict(fields, action="add", url=POST + "comment/child1/"))
        self.post(409, **dict(fields, url=BASE.removesuffix("comment/")))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(len(self.get()["threads"]), 2)

    def test_reject_post_comment_confusion_and_untrusted_urls(self):
        fields = self.post_fields()
        for url in (POST + "comment/child/", POST + "title/child/", POST + "comment/",
                    "https://www.reddit.com/r/sample/s/code", POST + "foo%2Fbar",
                    POST.replace("https:", "http:"), POST.replace(".com/", ".com.invalid/"),
                    POST.replace("www.", "account@www."), POST + "../", POST + "title\\more"):
            with self.subTest(url=url):
                self.post(400, **dict(fields, url=url))
        for wrong in (dict(action="add"), dict(day=self.day(1)), dict(until=self.day(-1)),
                      dict(body="never store the draft"), dict(domain="unknown")):
            self.post(400, **dict(fields, **wrong))
        self.assertEqual(len(self.get()["threads"]), 1)

    def test_post_replies_checks_and_continuations_stay_on_their_own_thread(self):
        old, new = self.post(**self.post_fields())["threads"]
        ident = new["id"]
        own = POST + "comment/own/"
        self.post(action="continue", id=ident, day=self.day(0), url=own, note="已补充信息")
        self.post(400, action="continue", id=ident, day=self.day(0), url=BASE+"wrong/", note="不同帖子")
        self.post(400, action="continue", id=ident, day=self.day(0), url=POST, note="须填写评论")
        with self.assertRaises(ValueError):
            watches.record(self.root, ident, dict(status="ok", replies=[dict(url=BASE+"other/")]))
        first = dict(kind="direct", parent_url="", url=POST+"comment/first/")
        nested = dict(kind="nested", parent_url=own, url=POST+"comment/next/")
        report = dict(status="ok", replies=[first, nested, dict(url=own)])
        with patch.object(watches.reddit_replies, "fetch_replies", return_value=report) as fetch:
            result = self.post(action="check", id=ident)
            self.post(429, action="check", id=ident)
            fetch.assert_called_once_with(POST)
        self.assertEqual(result["threads"][0], old)
        self.assertEqual(len(result["unread_keys"]), 2)
        replies = result["threads"][1]["replies"]
        self.assertEqual({r["url"]:r["parent_url"] for r in replies}, {first["url"]:"", nested["url"]:own})
        self.post(action="read", id=ident, keys=result["unread_keys"])
        self.assertEqual(self.get(SUMMARY)["unread_keys"], [])
        self.post(action="pause", id=ident, paused=True)
        self.post(400, action="check", id=ident)
        self.post(action="extend", id=ident, until=self.day(10))
        self.assertTrue(self.get()["threads"][1]["active"])

    def test_daily_cli_reports_root_kind_and_accepts_verified_top_level_reply(self):
        self.post(**self.post_fields())
        output = StringIO()
        with patch.object(watches, "ROOT", self.root), patch("sys.argv", ["watches", "due"]), patch("sys.stdout", output):
            watches.main()
        old, new = json.loads(output.getvalue())["threads"]
        self.assertEqual(old["kind"], "comment")
        self.assertEqual((new["kind"], new["comment_url"]), ("post", POST))
        report = dict(status="ok", replies=[dict(kind="direct", url=POST+"comment/incoming/")])
        with (patch.object(watches, "ROOT", self.root), patch("sys.argv", ["watches", "record", new["id"]]),
              patch("sys.stdin", StringIO(json.dumps(report))), patch("sys.stdout", StringIO())):
            watches.main()
        self.assertEqual(len(self.get(SUMMARY)["unread_keys"]), 1)

    def test_reject_unsafe_or_ambiguous_writes(self):
        before = self.path.read_bytes()
        for url in (BASE.replace("https:", "http:") + "bad/",
                    BASE.replace(".com/", ".com.invalid/") + "bad/",
                    BASE.replace("www.", "name@www.") + "bad/",
                    BASE + "../other/", "https://www.reddit.com/r/sample/s/short/",
                    "https://www.reddit.com/r/sample/comments/abc123/"):
            with self.subTest(url=url):
                self.post(400, action="add", topic="虚构", url=url, day=self.day(0), until=self.day(7))
        self.post(400, action="continue", id="001", day=self.day(0), note="错帖",
                  url=BASE.replace("abc123", "other") + "wrong/")
        self.post(400, action="pause", id="001", paused="true")
        self.post(400, action="pause", id="001", paused=True, filename="../other")
        self.post(404, action="pause", id="999", paused=True)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(len(self.get()["threads"]), 1)
