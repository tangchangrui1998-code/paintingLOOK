"""Private reply inbox contract. All records and request bodies are synthetic."""
from datetime import datetime, timedelta
from email.message import Message
from io import BytesIO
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
