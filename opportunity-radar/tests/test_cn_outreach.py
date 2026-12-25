"""Domestic 知乎/小红书 reply targets and own-post registration."""
from email.message import Message
from io import BytesIO
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from backend import cn_outreach, database
from backend.web import api


TARGET = {
    "platform": "小红书",
    "target": "https://www.xiaohongshu.com/explore/6b2c703a000000001b028dc7",
    "topic": "AI 视频返工最多的 3 个坑",
    "context": "你做视频返工最多的是哪一步？",
    "draft": "同款。我现在会先查字幕配音对齐，再查画面和文案是否对位。你最先查哪一步？",
    "checked_at": "2026-12-24T13:20:00+08:00",
}

REGISTER = {
    "action": "register", "platform": "小红书", "kind": "评论",
    "url": "https://www.xiaohongshu.com/explore/6b2c9da800000000260124d6",
    "title": "AI 视频返工最多的 3 个坑",
    "topic": "AI 视频返工最多的 3 个坑",
    "source_target": TARGET["target"],
    "day": "2026-12-24",
}


class TargetTest(unittest.TestCase):
    def test_normalizes_targets_and_report_errors(self):
        target = cn_outreach.normalize_targets([TARGET])[0]
        self.assertEqual(target["domain"], "视频与剪辑")
        self.assertEqual(target["post"], "")
        self.assertEqual(target["checked_at"], "2026-12-24T13:20:00+08:00")
        bad = [
            dict(TARGET, platform="闲鱼"),
            dict(TARGET, target="https://evil.example/x"),
            dict(TARGET, target="http://www.xiaohongshu.com/explore/1"),
            dict(TARGET, topic=""),
            dict(TARGET, draft=""),
            dict(TARGET, extra="x"),
            dict(TARGET, checked_at="2026-12-24T13:20:00"),
            dict(TARGET, checked_at="2999-01-01T00:00:00+08:00"),
        ]
        for item in bad:
            with self.subTest(item=item), self.assertRaises(cn_outreach.Invalid):
                cn_outreach.normalize_targets([item])
        with self.assertRaisesRegex(cn_outreach.Invalid, "第 2 条"):
            cn_outreach.normalize_targets([TARGET, dict(TARGET, platform="闲鱼")])
        with self.assertRaises(cn_outreach.Invalid):
            cn_outreach.normalize_targets([])


class StoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        database.initialize(self.root)
        self.targets = cn_outreach.normalize_targets([TARGET])
        cn_outreach.write_targets(self.root, self.targets)

    def test_feed_lists_targets_and_register_marks_used_target(self):
        feed = cn_outreach.feed(self.root)
        self.assertEqual(len(feed["targets"]), 1)
        self.assertFalse(feed["targets"][0]["replied"])
        self.assertEqual(feed["published"], [])

        result = cn_outreach.change(self.root, REGISTER)
        self.assertEqual(len(result["published"]), 1)
        self.assertEqual(result["published"][0]["kind"], "评论")
        self.assertTrue(result["targets"][0]["replied"])

        again = cn_outreach.change(self.root, dict(REGISTER, title="更新后的标题"))
        self.assertEqual(again["id"], result["id"])
        self.assertEqual(len(again["published"]), 1)
        self.assertEqual(again["published"][0]["title"], "更新后的标题")

        removed = cn_outreach.change(self.root, {"action": "delete", "id": result["id"]})
        self.assertEqual(removed["published"], [])
        self.assertFalse(removed["targets"][0]["replied"])
        with self.assertRaises(LookupError):
            cn_outreach.change(self.root, {"action": "delete", "id": result["id"]})

    def test_registration_validates_platform_kind_host_and_link(self):
        bad = [
            dict(REGISTER, platform="闲鱼"),
            dict(REGISTER, kind="文章"),
            dict(REGISTER, url="https://evil.example/explore/1"),
            dict(REGISTER, url="http://www.xiaohongshu.com/explore/1"),
            dict(REGISTER, url=""),
            dict(REGISTER, title=""),
            dict(REGISTER, day="12-24"),
            dict(REGISTER, source_target="https://evil.example/x"),
            dict(REGISTER, action="draft"),
            dict(REGISTER, extra="x"),
        ]
        for item in bad:
            with self.subTest(item=item), self.assertRaises(cn_outreach.Invalid):
                cn_outreach.change(self.root, item)
        feed = cn_outreach.feed(self.root)
        self.assertEqual(feed["published"], [])
        self.assertFalse(feed["targets"][0]["replied"])

    def test_zhihu_kinds_and_default_day(self):
        payload = dict(REGISTER, platform="知乎", kind="回答",
                       url="https://www.zhihu.com/question/14014112809/answer/2117214162141173308",
                       source_target="https://www.zhihu.com/question/14014112809")
        del payload["day"]
        result = cn_outreach.change(self.root, payload)
        self.assertEqual(result["published"][0]["kind"], "回答")
        self.assertRegex(result["published"][0]["day"], r"^\d{4}-\d{2}-\d{2}$")

    def test_duplicate_registration_cannot_move_existing_replies_to_another_target(self):
        saved = cn_outreach.register(self.root, REGISTER)
        with self.assertRaises(cn_outreach.Invalid):
            cn_outreach.register(self.root, dict(REGISTER, source_target=TARGET["target"] + "/2"))
        with self.assertRaises(cn_outreach.Invalid):
            cn_outreach.register(self.root, dict(REGISTER, create_only=True, title="另一个窗口的草稿"))
        self.assertEqual(cn_outreach.feed(self.root)["published"], saved["published"])

    def test_deleted_publication_id_is_never_reissued(self):
        first = cn_outreach.register(self.root, REGISTER)
        delete = {"action": "delete", "id": first["id"]}
        cn_outreach.remove(self.root, delete)
        database.initialize(self.root)
        restored = cn_outreach.register(self.root, REGISTER)
        self.assertGreater(restored["id"], first["id"])
        with self.assertRaises(LookupError):
            cn_outreach.remove(self.root, delete)
        self.assertEqual(cn_outreach.feed(self.root)["published"], restored["published"])

    def test_http_contract(self):
        status, body = api.get(self.root, "/api/cn-outreach")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["targets"]), 1)
        self.assertEqual(api.get(self.root, "/api/cn-outreach?x=1")[0], 404)

        raw = json.dumps(REGISTER).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(raw))
        request = SimpleNamespace(path="/api/cn-outreach", rfile=BytesIO(raw), headers=headers)
        status, body = api.post(request, self.root)
        self.assertEqual(status, 200)
        self.assertEqual(len(body["published"]), 1)
        self.assertEqual(len(body["targets"]), 1)

        bad = json.dumps(dict(REGISTER, url="https://evil.example/x")).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(bad))
        request = SimpleNamespace(path="/api/cn-outreach", rfile=BytesIO(bad), headers=headers)
        status, body = api.post(request, self.root)
        self.assertEqual(status, 400)
        self.assertIn("error", body)


if __name__ == "__main__":
    unittest.main()
