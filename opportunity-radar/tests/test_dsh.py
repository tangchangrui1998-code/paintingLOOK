"""DSH task sheets, local scheduling, public hand-off and receipts on a disposable DB."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from email.message import Message
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from backend import cli, cn_outreach, cn_tracking, database, dsh, xianyu
from backend.common import TZ
from backend.web import api


NOW = datetime(2026, 1, 10, 10, tzinfo=TZ)
HOUR = timedelta(hours=1)
NOTE = "https://www.xiaohongshu.com/explore/test123"
ARTICLE = "https://zhuanlan.zhihu.com/p/12345"
ITEM = "https://www.goofish.com/item?id=45678"


class SheetTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        database.initialize(self.root)

    def save(self, version=0, **options):
        return dsh.change(self.root, dict(action="save", version=version,
                                          config=dict(dsh.DEFAULT, **options)), NOW)

    def post(self, data):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(raw))
        return api.post(SimpleNamespace(path="/api/dsh", headers=headers, rfile=BytesIO(raw)), self.root)

    def command(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with patch.object(cli, "ROOT", self.root), patch("sys.argv", ["radar.py", *args]), \
                redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(cli.main(), expected, err.getvalue())
        if expected:
            self.assertTrue(err.getvalue())
            self.assertEqual(out.getvalue(), "")
            return None
        return json.loads(out.getvalue())

    def register(self):
        for url, platform, kind in ((ARTICLE, "知乎", "文章"), (NOTE, "小红书", "笔记")):
            cn_outreach.change(self.root, dict(action="register", platform=platform, kind=kind,
                                              title="private-title", topic="private-topic", url=url))
        return xianyu.change(self.root, dict(action="register", url=ITEM, title="private-listing",
                                             offer="private-offer", price=98))["id"]

    def test_selected_platforms_limits_and_keyword_rotation(self):
        self.register()
        saved = self.save(platforms=["知乎", "闲鱼"], per_platform=7, queries=["  报价", "返工", "报价  "])
        self.assertEqual(saved["config"]["queries"], ["报价", "返工"])
        for query, outcome in (("报价", "done"), ("返工", "skip"), ("报价", "done")):
            sheet = dsh.change(self.root, {"action": "generate"}, NOW)["pending"]
            self.assertEqual(sheet["trigger"], "manual")
            self.assertEqual(sheet["search"], [dict(platform=p, query=query, limit=7)
                                               for p in ("知乎", "闲鱼")])
            self.assertEqual([row["url"] for row in sheet["cn_check"]], [ARTICLE])
            self.assertEqual([row["url"] for row in sheet["xianyu_check"]], [ITEM])
            dsh.change(self.root, dict(action=outcome, id=sheet["id"]), NOW)
        self.assertEqual([log["outcome"] for log in dsh.feed(self.root)["recent"]], ["done", "skip", "done"])

    def test_scheduled_catchup_restart_concurrent_ticks_and_disable(self):
        self.assertIsNone(dsh.tick(self.root, NOW))
        saved = self.save(enabled=True, hours=3)
        self.assertEqual(saved["next_at"], (NOW + 3 * HOUR).isoformat())
        self.assertIsNone(dsh.tick(self.root, NOW + 3 * HOUR - timedelta(seconds=1)))
        database.initialize(self.root)
        late = NOW + 48 * HOUR
        with ThreadPoolExecutor(max_workers=4) as pool:
            sheets = list(pool.map(lambda _: dsh.tick(self.root, late), range(4)))
        self.assertTrue(all(sheet == sheets[0] for sheet in sheets))
        self.assertEqual(sheets[0]["trigger"], "schedule")
        self.assertEqual(dsh.feed(self.root)["next_at"], (late + 3 * HOUR).isoformat())
        database.initialize(self.root)
        self.assertEqual(dsh.tick(self.root, late + 3 * HOUR), sheets[0])
        with database.session(self.root) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM cn_dsh_sheets").fetchone()[0], 1)
        disabled = self.save(version=1, enabled=False)
        self.assertIsNone(disabled["next_at"])
        self.assertEqual(disabled["pending"], sheets[0])
        dsh.change(self.root, dict(action="done", id=sheets[0]["id"]), late + 4 * HOUR)
        database.initialize(self.root)
        self.assertIsNone(dsh.tick(self.root, late + 7 * HOUR))
        self.assertEqual(len(dsh.feed(self.root)["recent"]), 1)

    def test_scheduled_checks_use_public_times_and_include_exact_cutoff(self):
        listing = self.register()
        self.save(enabled=True, hours=3, queries=[])
        cn_tracking.record(self.root, [
            cn_tracking.normalize_check(dict(url=url, checked_at=when.isoformat(), status="ok"))
            for url, when in ((NOTE, NOW), (ARTICLE, NOW + HOUR))])
        # The manual backfill must not reset the public-check clock.
        xianyu.record_checks(self.root, [xianyu.normalize_check(dict(url=ITEM, checked_at=NOW.isoformat(), views=7))])
        xianyu.change(self.root, dict(action="metrics", id=listing, chats=3))
        sheet = dsh.tick(self.root, NOW + 3 * HOUR)
        self.assertEqual(sheet["search"], [])
        self.assertEqual([row["url"] for row in sheet["cn_check"]], [NOTE])
        self.assertEqual([row["url"] for row in sheet["xianyu_check"]], [ITEM])
        dsh.change(self.root, dict(action="done", id=sheet["id"]), NOW + 3 * HOUR)
        manual = dsh.change(self.root, dict(action="generate"), NOW + 3 * HOUR)["pending"]
        self.assertEqual({row["url"] for row in manual["cn_check"]}, {NOTE, ARTICLE})

    def test_check_only_plan_without_registrations_creates_no_empty_sheet(self):
        self.save(enabled=True, hours=1, queries=[])
        self.assertIsNone(dsh.tick(self.root, NOW + HOUR))
        self.assertEqual(dsh.feed(self.root)["next_at"], (NOW + 2 * HOUR).isoformat())
        self.assertEqual(self.post({"action": "generate"})[0], 400)
        self.assertEqual(dsh.feed(self.root)["recent"], [])

    def test_batch_cap_does_not_strand_unchecked_links(self):
        with database.session(self.root) as db, db:
            db.executemany("""INSERT INTO cn_published(url,platform,kind,title,day,created_at)
                              VALUES (?,'知乎','文章','标题','2026-01-01',?)""",
                           [(ARTICLE + str(n), NOW.isoformat()) for n in range(61)])
        self.save(enabled=True, hours=1, queries=[])
        sheet = dsh.tick(self.root, NOW + HOUR)
        self.assertEqual(len(sheet["cn_check"]), 60)
        seen = {item["url"] for item in sheet["cn_check"]}
        cn_tracking.record(self.root, [cn_tracking.normalize_check(dict(
            url=url, checked_at=(NOW + HOUR).isoformat(), status="ok")) for url in seen])
        dsh.change(self.root, dict(action="done", id=sheet["id"]), NOW + HOUR)
        next_sheet = dsh.tick(self.root, NOW + 2 * HOUR)
        self.assertNotIn(next_sheet["cn_check"][0]["url"], seen)

    def test_cli_public_handoff_excludes_sales_notes_authors_and_drafts(self):
        listing = self.register()
        cn_tracking.record(self.root, [cn_tracking.normalize_check(dict(
            url=ARTICLE, checked_at=NOW.isoformat(), status="ok", note="private-check",
            replies=[dict(author="private-user", text="private-message", draft="private-draft")]))])
        xianyu.record_checks(self.root, [xianyu.normalize_check(dict(
            url=ITEM, checked_at=NOW.isoformat(), views=71, wants=5, note="private-context"))])
        xianyu.change(self.root, dict(action="metrics", id=listing, chats=4, orders=2, paid=1,
                                     refunds=0, revenue=462.75, note="private-sales-note"))
        task = self.command("dsh-tasks", "--generate")["pending"]
        self.assertEqual(len(task["cn_check"]), 2)
        self.assertEqual(len(task["xianyu_check"]), 1)
        for link in task["cn_check"] + task["xianyu_check"]:
            self.assertEqual(set(link), {"id", "platform", "url", "checked_at"})
        public = self.command("xianyu-list")
        self.assertEqual(public["items"], [dict(id=listing, url=ITEM, checked_at=NOW.isoformat(),
                                                 metrics={"views": 71, "wants": 5})])
        for handoff in (task, public):
            text = json.dumps(handoff)
            for field in ("private-", "462.75", "paid", "revenue", "chats", "refunds", "orders", "draft"):
                self.assertNotIn(field, text)
        # Actual records remain available only in the local views.
        self.assertEqual(xianyu.feed(self.root)["items"][0]["metrics"]["revenue"], 462.75)
        self.assertEqual(cn_tracking.inbox(self.root)["unread"], 1)

    def test_api_validates_inputs_and_rejects_stale_configs_without_side_effects(self):
        self.assertEqual(api.get(self.root, "/api/dsh?extra=1")[0], 404)
        before = api.get(self.root, "/api/dsh")[1]
        for options in (dict(platforms=[]), dict(platforms=["知乎", "知乎"]), dict(platforms=["unknown"]),
                        dict(platforms=[{}]), dict(queries=["  "]), dict(queries=["a"] * 31),
                        dict(queries=["a" * 101]), dict(queries=["a\nb"]), dict(queries=[1]),
                        dict(enabled=1), dict(hours=True), dict(hours=2), dict(per_platform=False),
                        dict(per_platform=0), dict(per_platform=21), dict(extra=1)):
            with self.subTest(options=options):
                data = dict(action="save", version=0, config=dict(dsh.DEFAULT, **options))
                self.assertEqual(self.post(data)[0], 400)
        for payload in ([], {}, {"action": "wrong"}, {"action": "done", "id": True},
                        {"action": "skip", "id": 0}, {"action": "skip", "id": 2**63},
                        {"action": "generate", "extra": 1}, {"action": "save", "config": dsh.DEFAULT},
                        b'{"action":"generate","action":"generate"}', b'invalid'):
            with self.subTest(payload=payload):
                self.assertEqual(self.post(payload)[0], 400)
        self.assertEqual(api.get(self.root, "/api/dsh"), (200, before))
        data = dict(action="save", version=0, config=dict(dsh.DEFAULT, enabled=True))
        code, fresh = self.post(data)
        self.assertEqual((code, fresh["version"]), (200, 1))
        self.assertEqual(self.post(dict(data, config=dsh.DEFAULT))[0], 409)
        self.assertEqual(api.get(self.root, "/api/dsh"), (200, fresh))

    def test_cli_and_api_share_pending_sheet_and_once_only_receipts(self):
        dsh.change(self.root, dict(action="save", version=0,
                                    config=dict(dsh.DEFAULT, enabled=True, hours=1)),
                   datetime.now(TZ) - 2 * HOUR)
        self.assertIsNone(self.command("dsh-tasks")["pending"])
        first = self.command("dsh-tasks", "--due")["pending"]
        self.assertEqual(self.command("dsh-tasks", "--due")["pending"], first)
        self.assertEqual(self.post({"action": "generate"})[0], 409)
        self.assertEqual(self.post({"action": "done", "id": first["id"] + 1})[0], 409)
        self.assertEqual(self.command("dsh-tasks")["pending"], first)
        self.assertEqual(self.command("dsh-tasks", "--done", str(first["id"])), {"pending": None})
        self.command("dsh-tasks", "--done", str(first["id"]), expected=1)
        code, feed = self.post({"action": "generate"})
        self.assertEqual(code, 200)
        second = feed["pending"]
        self.assertNotEqual(second["id"], first["id"])
        self.assertEqual(self.post({"action": "skip", "id": first["id"]})[0], 409)
        self.assertEqual(self.command("dsh-tasks", "--skip", str(second["id"])), {"pending": None})
        logs = api.get(self.root, "/api/dsh")[1]["recent"]
        self.assertEqual([row["outcome"] for row in logs], ["skip", "done"])
        self.assertTrue(all(row["finished_at"] and "payload" not in row for row in logs))
        with database.session(self.root) as db:
            self.assertEqual([row[0] for row in db.execute("SELECT payload FROM cn_dsh_sheets")], ["{}", "{}"])
