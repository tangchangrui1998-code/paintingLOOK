"""Trace public topic links through a disposable local research database."""
from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend import database, monitor, store
from backend.ai import policy
from backend.common import TZ, stamp, write
from backend.reports import domains, snapshot
from backend.store import comparison, overview


NOW = datetime(2026, 12, 25, 0, 10, tzinfo=TZ)
DAY = NOW.date()
VIDEO = "视频与剪辑"
TOPIC = "https://forum.shotcut.org/t/"
FORUMS = [
    ("Shotcut", "forum.shotcut.org", VIDEO),
    ("Audacity", "forum.audacityteam.org", "音频与语音"),
    ("Krita Artists", "krita-artists.org", "图像与设计"),
    ("n8n", "community.n8n.io", "AI 与自动化"),
    ("LibreOffice", "ask.libreoffice.org", "文档与数据"),
    ("Docker", "forums.docker.com", "开发与运维"),
    ("Frappe", "discuss.frappe.io", "运营与商业"),
]


class ForumEvidenceTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = database.connect(":memory:", root=self.root)
        self.addCleanup(self.db.close)

    def lead(self, url, source="Shotcut", title="Video or audio export?", excerpt="Test topic"):
        self.db.execute("INSERT INTO leads VALUES(?,?,?,?,?,?,?,?)",
                        (url, source, stamp(NOW), title, excerpt, "", stamp(NOW), stamp(NOW)))

    def test_seven_topic_sources_use_their_own_domain_and_never_enter_model_queue(self):
        for source, host, _ in FORUMS:
            self.lead(f"https://{host}/t/17", source)
        self.assertEqual(store.sync(self.db, {}, {}), 7)
        self.assertEqual(store.sync(self.db, {}, {}), 0)
        self.assertEqual(store.claim_candidates(self.db, 10), [])
        self.assertEqual(overview.read(self.db, DAY)["total"], 7)
        for source, host, domain in FORUMS:
            with self.subTest(source=source):
                item, = store.list_items(self.db, source=source, domain=domain)["items"]
                self.assertEqual(item["kind"], "公开讨论")
                self.assertEqual(item["date"], str(DAY))
                self.assertEqual(item["url"], f"https://{host}/t/17")
                self.assertEqual(item["ai_status"], "excluded")
                self.assertEqual(overview.read(self.db, DAY, domain)["sources"], {source: 1})
                with self.assertRaises(policy.AnalysisError):
                    policy.public_fields(item)

    def test_bad_topic_origins_do_not_enter_research_or_reports(self):
        self.lead("https://forum.shotcut.org.invalid/t/1")
        self.lead("https://forum.audacityteam.org/t/2")
        self.lead("https://forum.shotcut.org/latest.rss")
        self.lead(TOPIC + "3", "Hacker News")
        self.lead(TOPIC + "example/3", "Hacker News")
        self.lead(TOPIC + "4")
        self.assertEqual(store.sync(self.db, {}, {}), 1)
        data = snapshot.workspace(self.db, NOW, self.root)
        self.assertEqual([row["url"] for row in data["leads"]], [TOPIC + "4"])

    def test_manual_domain_survives_new_revision_and_controls_workspace_and_monitor(self):
        self.lead(TOPIC + "7", title="Export problem")
        store.sync(self.db, {}, {})
        item, = store.list_items(self.db)["items"]
        item_id = item["id"]
        manual = "音频与语音"
        store.set_domain(self.db, item_id, manual, 1)
        self.db.execute("UPDATE leads SET title='Updated export problem'")
        store.sync(self.db, {}, {})
        current = store.get_item(self.db, item_id)
        self.assertEqual((current["domain"], current["domain_source"], current["revision"]), (manual, "manual", 2))
        self.assertFalse(any(x["eligible"] for x in store.history(self.db, item_id)["evidence"]))
        payload = snapshot.workspace(self.db, NOW, self.root)
        self.assertEqual(domains.project(self.db, payload, VIDEO)["leads"], [])
        self.assertEqual(len(domains.project(self.db, payload, manual)["leads"]), 1)
        rule = dict(id="sample", domain=manual, topic="", include=["export"], exclude=[])
        result = monitor.read(self.db, DAY, dict(days=7, rules=[rule]))
        self.assertEqual(result["results"][0]["ids"], [item_id])
        self.assertEqual(result["evidence"][item_id]["fingerprint"], current["fingerprint"])
        self.assertEqual(store.set_domain(self.db, item_id, "", 2)["domain"], VIDEO)

    def test_digest_and_comparison_use_relevant_topics_only(self):
        self.lead(TOPIC + "1", title="Cannot batch translate subtitles")
        self.lead(TOPIC + "2", title="Bulk subtitle translation failed")
        store.sync(self.db, {}, {})
        data = overview.read(self.db, DAY, VIDEO, days=7)
        topic, = data["groups"]
        self.assertEqual(topic["key"], VIDEO + "/subtitle-batch")
        self.assertEqual(len(topic["ids"]), 2)
        self.assertEqual(data["payment_ids"], [])
        self.assertEqual({r["source"] for r in data["evidence"].values()}, {"Shotcut"})
        product = ["Example", "视频", "", "", "https://example.org", "Limit", TOPIC + "title/1", ""]
        write(self.root / "intel/products" / f"{DAY}.jsonl", json.dumps(product))
        card, = comparison.read(self.db, DAY, VIDEO, root=self.root)["products"]
        match, = card["matches"]
        self.assertEqual(match["reason"], "反馈来源链接一致")
        store.review(self.db, match["id"], "user", "ignored", "irrelevant", 1)
        self.assertEqual(overview.read(self.db, DAY, VIDEO)["groups"], [])
        self.assertEqual(comparison.read(self.db, DAY, VIDEO, root=self.root)["products"][0]["matches"], [])

    def test_original_and_renamed_topic_share_a_vote_and_domain_but_not_a_reply(self):
        self.lead(TOPIC + "7", title="Export problem")
        archived = dict(source="Shotcut", topic="导出", date=str(DAY), note="导出失败", pay="已有支出",
                        url=TOPIC + "export-broken/7/")
        store.sync(self.db, {"needs": [archived]}, {})
        data = overview.read(self.db, DAY, VIDEO)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["evidence"][data["payment_ids"][0]]["url"], archived["url"])
        for path in ("7/2", "export-broken/7/2", "7#reply", "7?posted=true"):
            self.assertNotEqual(overview._url_key(TOPIC + path), overview._url_key(archived["url"]))
        raw, = store.list_items(self.db, q="Export problem")["items"]
        store.set_domain(self.db, raw["id"], "音频与语音", 1)
        payload = snapshot.workspace(self.db, NOW, self.root)
        payload["needs"] = [archived]
        self.assertEqual(domains.labels(self.db, payload)[archived["url"]], "音频与语音")
        self.assertEqual(overview.read(self.db, DAY, VIDEO)["total"], 0)
        self.assertEqual(overview.read(self.db, DAY, "音频与语音")["total"], 1)

    def test_local_export_preserves_topics_but_mirror_omits_forum_posts_and_receipts(self):
        self.lead(TOPIC + "1", excerpt="local forum text")
        self.lead("https://github.com/demo/app/issues/1", "GitHub")
        for source in ("Shotcut", "GitHub"):
            self.db.execute("INSERT INTO runs VALUES(NULL,?,?,?,?,?,?)", (stamp(NOW), source, 1, 1, 1, "ok"))
        write(self.root / "dashboard.html.in", "__DATA__")
        write(self.root / "reviews" / f"{DAY}.json", json.dumps(dict(decision="Review", coverage="Test", items=[])))
        with redirect_stdout(StringIO()):
            snapshot.render(self.db, NOW, self.root, finalize=True)
        reports = self.root / "reports"
        local = json.loads((reports / "index.html").read_text())
        self.assertEqual({r["source"] for r in local["leads"]}, {"Shotcut", "GitHub"})
        self.assertEqual({r["source"] for r in local["sources"]}, {"Shotcut", "GitHub"})
        self.assertIn("local forum text", (reports / "inbox.json").read_text())
        mirror = json.loads((reports / "aliyun/index.html").read_text().split("\n", 1)[1])
        self.assertEqual([r["source"] for r in mirror["leads"]], ["GitHub"])
        self.assertEqual([r["source"] for r in mirror["sources"]], ["GitHub"])
