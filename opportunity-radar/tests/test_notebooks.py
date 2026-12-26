"""Private notebook contracts against a fresh temporary DB. No network or live data."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from email.message import Message
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from backend import database, notebooks, store
from backend.common import TZ
from backend.reports import snapshot
from backend.web import api
from backend.web.server import Dashboard


def entry(value, revision=0):
    return {"revision": revision, "value": value}


def link(identifier):
    return {"id": identifier, "name": "test " + identifier}


def experiment(identifier):
    return dict(link(identifier), phase="待调查", url="https://sample.invalid/post")


def monitor(identifier):
    return dict(link(identifier), domain="all", topic="", include=["batch", "自动化"],
                exclude=["release"], seen=["a"*64])


class NotebookTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        database.initialize(self.root)

    def request(self, body, path="/api/notebooks", **overrides):
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        headers = Message()
        fields = {"Host": "127.0.0.1:1234", "Origin": "http://127.0.0.1:1234", "X-Radar": "collect",
                  "Content-Type": "application/json", "Content-Length": str(len(raw))}
        for key, value in {**fields, **overrides}.items():
            headers[key] = value
        # Exercise the actual same-origin guard without starting a server.
        request = object.__new__(Dashboard)
        request.server = SimpleNamespace(root=self.root, server_port=1234)
        request.rfile, request.headers, request.path = BytesIO(raw), headers, path
        request.send = lambda code, data: (code, data)
        return request.do_POST()

    def save(self, action="save", **changes):
        return self.request(dict(action=action, changes=changes))

    def read(self, action="read"):
        code, data = self.request({"action": action})
        self.assertEqual(code, 200)
        return data["entries"]

    def test_read_requires_same_origin_guard_and_user_data_is_not_in_reports(self):
        self.assertEqual(api.get(self.root, "/api/notebooks")[0], 404)
        for headers in ({"Origin": ""}, {"Host": "example.invalid"}, {"X-Radar": ""},
                        {"Origin": "http://127.0.0.1:5678"}, {"Transfer-Encoding": "chunked"}):
            self.assertEqual(self.request({"action": "read"}, **headers)[0], 403)
        marker = "private-synthetic-test-value"
        self.assertEqual(self.save(replies=entry({"thread": marker}),
                                   monitors=entry([dict(monitor("one"), include=[marker])]))[0], 200)
        (self.root / "dashboard.html.in").write_text("<html>__DATA__</html>")
        now = datetime(2026, 1, 1, tzinfo=TZ)
        (self.root / "reviews").mkdir()
        (self.root / "reviews/2026-01-01.json").write_text('{"decision":"test","coverage":"test","items":[]}')
        with database.session(self.root) as db, patch("builtins.print"):
            snapshot.render(db, now, self.root, finalize=True)
            self.assertEqual(store.claim_candidates(db, 10), [])
        self.assertTrue((self.root / "reports/aliyun/index.html").exists())
        for path in (self.root / "reports").rglob("*"):
            if path.is_file():
                self.assertNotIn(marker, path.read_text())
        code, workspace = api.get(self.root, "/api/workspace")
        self.assertEqual(code, 200)
        self.assertNotIn(marker, json.dumps(workspace))

    def test_upgrade_keeps_existing_state_and_creates_verified_copy_once(self):
        with database.session(self.root) as db, db:
            db.execute("DROP TABLE private_notebooks")
            db.execute("INSERT INTO runs(source,started,ok) VALUES('demo','2026-01-01',1)")
        database.initialize(self.root)
        backup = self.root / "data/backups/pre-notebooks.sqlite"
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute("SELECT source FROM runs").fetchone()[0], "demo")
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='private_notebooks'").fetchone())
        self.assertEqual(self.save(replies=entry({"demo": "hello"}))[0], 200)
        before = backup.stat().st_mtime_ns
        database.initialize(self.root)
        self.assertEqual(self.read()["replies"], entry({"demo": "hello"}, 1))
        self.assertEqual(backup.stat().st_mtime_ns, before)

    def test_round_trip_all_books_and_two_experiments_on_one_url(self):
        evidence = [{"title": "note", "url": "", "archivedObservation": 1, "revision": 2}]
        data = {
            "experiments": [dict(experiment("one"), evidence=evidence, future="kept",
                                 opportunities=[link("idea")]), experiment("two")],
            "opportunities": {"idea": dict(link("idea"), custom=True, evidence=evidence)},
            "ideas": {"test": dict(stage="待调查", note="check")},
            "interviews": [dict(id=2, note="anonymous", accepted=False)],
            "outreach": {"forum": dict(stage="已回复", draft="draft")},
            "posts": dict(selected="a", drafts=[dict(id="a", community="demo", title="post", body="body",
                          domain="未分类", published="https://www.reddit.com/r/demo/comments/ab01/")]),
            "replies": {"thread": "draft"},
            "followup": [dict(id="test", title="question", note="done", action="wait", due="",
                              noted="2026-01-01", next="wait", why="follow", draft="")],
            "monitors": [monitor("custom"), dict(monitor("topic"), domain="视频与剪辑", include=[],
                                                exclude=[], topic="视频与剪辑/retired-topic")],
        }
        self.assertEqual(self.read(), {})
        self.assertEqual(self.save(**{k: entry(v) for k, v in data.items()}),
                         (200, {"revisions": dict.fromkeys(data, 1)}))
        self.assertEqual(self.read(), {k: entry(v, 1) for k, v in data.items()})
        self.assertFalse(self.read("previous"))

    def test_monitor_backup_undo_and_stale_read_receipts(self):
        original = [monitor("one")]
        self.assertEqual(self.save("restore", monitors=entry(original))[0], 200)
        self.assertEqual(self.read("previous"), {"monitors": entry([])})
        updated = [dict(original[0], seen=["a"*64, "b"*64])]
        self.assertEqual(self.save(monitors=entry(updated, 1))[0], 200)
        self.assertEqual(self.save(monitors=entry([], 1))[0], 409)
        self.assertEqual(self.save("restore", interviews=entry([]))[0], 200)
        self.assertEqual(self.read()["monitors"], entry(updated, 2))
        self.assertEqual(self.save("restore", monitors=entry(original, 2))[0], 200)
        self.assertEqual(self.read("previous"), {"monitors": entry(updated, 2)})
        self.assertEqual(self.save("restore", monitors=entry(updated, 3))[0], 200)
        self.assertEqual(self.read()["monitors"], entry(updated, 4))

    def test_monitor_limits_and_bad_restore_roll_back_all_books(self):
        seen = [f"{i:064x}" for i in range(3000)]
        rule = dict(monitor("a"*80), name="🍵"*30, include=["🍵"*24], seen=seen)
        rules = [rule, *(monitor(str(i)) for i in range(29))]
        self.assertEqual(self.save(monitors=entry(rules))[0], 200)
        for values in (rules+[monitor("extra")], [monitor("one")]*2, {}, [None]):
            self.assertEqual(self.save(monitors=entry(values, 1))[0], 400)
        for changes in [
            dict(id="__proto__"), dict(id="a"*81), dict(name=" leading"), dict(name="trailing\uFEFF"),
            dict(name="a\u0080b"), dict(name="🍵"*30+"x"), dict(domain="other"), dict(extra=True),
            dict(include=[]), dict(include=["🍵"*24+"x"]), dict(exclude=["x"]*13), dict(include=["a\nb"]),
            dict(seen=["A"*64]), dict(seen=["a"*64]*2), dict(seen=[*seen,"a"*64]), dict(seen=[{}]),
            dict(topic="视频与剪辑/batch", domain="视频与剪辑"),
            dict(topic="视频与剪辑/batch", domain="音频与语音", include=[], exclude=[]),
        ]:
            with self.subTest(field=next(iter(changes))):
                invalid = dict(monitor("one"), **changes)
                self.assertEqual(self.save("restore", monitors=entry([invalid], 1), interviews=entry([]))[0], 400)
        self.assertFalse(self.read("previous"))
        self.assertEqual(self.read(), {"monitors": entry(rules, 1)})

    def test_restore_evidence_resolves_by_identity_and_version_in_both_notebooks(self):
        repo = dict(id=1, day="2026-12-01", name="demo/one", intro="old excerpt")
        with closing(database.connect(":memory:", root=self.root)) as source:
            store.sync(source, {}, {"repos": [repo]})
            obs = store.get_item(source, 1, root=self.root)
        evidence = dict(observation=1, revision=1, title=obs["title"], url=obs["url"],
                        identity=obs["identity"], fingerprint=obs["fingerprint"])
        with database.session(self.root) as db:
            store.sync(db, {}, {"repos": [dict(repo, id=2, name="demo/two")]})
        books = {"experiments": entry([dict(experiment("test"), evidence=[evidence])]),
                 "opportunities": entry({"draft": dict(link("draft"), evidence=[evidence])})}
        self.assertEqual(self.save("restore", **books)[0], 200)

        def check(local_id):
            current = self.read()
            first = current["experiments"]["value"][0]["evidence"][0]
            self.assertEqual(first, current["opportunities"]["value"]["draft"]["evidence"][0])
            self.assertEqual(first["url"], evidence["url"])
            self.assertEqual(first.get("observation"), local_id)
            self.assertEqual(first.get("archivedObservation"), None if local_id else 1)
        check(None)  # id 1 refers to a different source.
        with database.session(self.root) as db:
            store.sync(db, {}, {"repos": [dict(repo, day="2026-12-03")]})
        check(2)  # A different local ID, same item and unchanged evidence.
        with database.session(self.root) as db:
            store.sync(db, {}, {"repos": [dict(repo, day="2026-12-04", intro="new excerpt")]})
        check(None)  # Source was revised; keep the old link but don't open the new content.

    def test_read_legacy_and_unverified_links_never_relies_on_numeric_id(self):
        with database.session(self.root) as db, db:
            store.sync(db, {}, {"repos": [dict(id=5, day="2026-12-01", name="demo/one", intro="excerpt")]})
            obs = store.get_item(db, 1, root=self.root)
            old = dict(observation=1, revision=1, url=obs["url"], title=obs["title"])
            altered = dict(old, identity=obs["identity"], fingerprint="different-intro")
            raw = [dict(experiment("legacy"), evidence=[old, altered])]
            db.execute("INSERT INTO private_notebooks(book,revision,payload) VALUES('experiments',1,?)",
                       (json.dumps(raw),))
        for e in self.read()["experiments"]["value"][0]["evidence"]:
            self.assertNotIn("observation", e)
            self.assertEqual(e["archivedObservation"], 1)
            self.assertEqual(e["url"], old["url"])

    def test_one_concurrent_writer_wins_and_stale_restore_cannot_clobber(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda value: self.save(replies=entry({"x": value})), ("one", "two")))
        self.assertEqual(sorted(code for code, _ in results), [200, 409])
        first = self.read()
        self.assertEqual(self.save("restore", interviews=entry([]), replies=entry({}))[0], 409)
        self.assertEqual(self.read(), first)
        self.assertFalse(self.read("previous"))

    def test_restore_snapshots_only_changed_books_and_undo_advances_revision(self):
        prior = {"a": "retained"}
        self.save(replies=entry(prior), interviews=entry([]))
        self.assertEqual(self.save("restore", replies=entry({"b": "new"}, 1), experiments=entry([experiment("x")])),
                         (200, {"revisions": {"replies": 2, "experiments": 1}}))
        before = {"replies": entry(prior, 1), "experiments": entry([])}
        self.assertEqual(self.read("previous"), before)
        # Editing another notebook and a rejected restore keep the undo point.
        self.save(interviews=entry([dict(id=1, note="keep")], 1))
        self.assertEqual(self.save("restore", **before)[0], 409)
        self.assertEqual(self.read("previous"), before)
        current = self.read()
        self.assertEqual(self.save("restore", **{k: entry(v["value"], current[k]["revision"])
                                                 for k, v in before.items()})[0], 200)
        self.assertEqual(self.read(), {"replies": entry(prior, 3), "experiments": entry([], 2),
                                       "interviews": current["interviews"]})
        self.assertEqual(self.read("previous"), {k: current[k] for k in before})
        self.assertEqual(self.save("restore", interviews=entry([], 2))[0], 200)
        self.assertEqual(self.read("previous"), {"interviews": current["interviews"]})

    def test_bad_content_and_ambiguous_requests_do_not_modify_private_data(self):
        for changes in [
            {}, {"unknown": entry({})}, {"replies": entry({}, True)}, {"replies": entry({}, -1)},
            {"posts": entry({"drafts": []})}, {"followup": entry([{}])}, {"ideas": entry({"a": 1})},
            {"interviews": entry([{"id": True, "note": ""}])}, {"replies": entry({"thread": []})},
            {"replies": entry({"__proto__": "reserved"})},
            {"outreach": entry({"x": {"draft": 3}})}, {"experiments": entry([experiment("x")]*2)},
            {"opportunities": entry({"a": dict(link("b"), evidence=[])})},
            {"experiments": entry([dict(experiment("x"), phase="unknown")])},
            {"experiments": entry([dict(experiment("x"), evidence=[{"observation": 1}])])},
            {"replies": entry({"t": "a"}), "experiments": entry([{"id": "no fields"}])},
        ]:
            with self.subTest(changes=changes):
                self.assertEqual(self.save("restore", **changes)[0], 400)
        for data in (b'{"action":"read","action":"previous"}', b'{"action":"save","changes":null}',
                     {"action": "read", "other": 2}, {"action": "delete"}):
            self.assertEqual(self.request(data)[0], 400)
        self.assertFalse(self.read())
        self.assertFalse(self.read("previous"))

    def test_size_limits_are_isolated_and_oversized_restore_rolls_back(self):
        value = {"subject": "a"*30000}
        self.assertEqual(self.save(replies=entry(value))[0], 200)
        self.assertEqual(self.request({"action": "collect", "padding": value}, path="/api/run")[0], 400)
        self.assertEqual(self.request({}, **{"Content-Length": str(notebooks.MAX_REQUEST + 1)})[0], 400)
        with patch.object(notebooks, "MAX_CONTENT", 30030):
            self.assertEqual(self.save("restore", interviews=entry([dict(id=1, note="another notebook")]))[0], 413)
        self.assertEqual(self.read(), {"replies": entry(value, 1)})
        self.assertFalse(self.read("previous"))
