"""Monitor queries run against synthetic, disposable evidence only."""
from datetime import date, datetime, timedelta
from email.message import Message
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from backend import database, monitor, store
from backend.common import TZ
from backend.store import overview
from backend.web import api
from backend.web.server import Dashboard

TODAY = date(2026, 12, 24)
VIDEO = "视频与剪辑"
ISSUE = "https://github.com/Comfy-Org/ComfyUI/issues/"


def rule(key="a", *words, domain="all", topic="", exclude=()):
    return dict(id=key, include=list(words), exclude=list(exclude), domain=domain, topic=topic)


class MonitorTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        database.initialize(self.root)
        self.db = database.connect(self.root/"data/radar.sqlite")
        self.addCleanup(self.db.close)

    def add(self, number, title="Video", body="", age=0):
        when = str(TODAY - timedelta(days=age))
        self.db.execute("INSERT INTO leads VALUES (?,?,?,?,?,?,?,?)",
                        (ISSUE + str(number), "GitHub", when, title, body, "", when, when))

    def read(self, *rules, days=7):
        return monitor.read(self.db, TODAY, dict(days=days, rules=list(rules)), root=self.root)

    def test_equal_periods_boundary_order_and_no_previous_samples(self):
        ages = [-1, 0, 5, 6, 7, 13, 14, 29, 30, 59, 60, 89, 90, 179, 180]
        for age in ages:
            self.add(age+2, age=age)
        store.sync(self.db, {}, {})
        for days in (7, 30, 90):
            data = self.read(rule("v","video"), rule("a","video", domain="音频与语音"),
                             rule("z","missing"), days=days)
            result, empty, none = data["results"]
            self.assertEqual(data["start"], str(TODAY - timedelta(days=days-1)))
            self.assertEqual(data["end"], str(TODAY))
            self.assertEqual(data["previous_start"], str(TODAY - timedelta(days=2*days-1)))
            self.assertEqual(data["previous_end"], str(TODAY - timedelta(days=days)))
            self.assertEqual([data["evidence"][i]["date"] for i in result["ids"]],
                             [str(TODAY - timedelta(days=d)) for d in ages if 0 <= d < days])
            self.assertEqual(result["previous"], sum(days <= d < days*2 for d in ages))
            self.assertFalse(empty["previous_available"])
            self.assertTrue(none["previous_available"])
            self.assertEqual(none["previous"], 0)

    def test_literal_terms_normalization_exclusion_and_no_cross_field_phrases(self):
        self.add(1, "failed again")
        self.add(2, "本地ＡＩ工具", "price $10")
        self.add(3, "Image Generation", "AI")
        self.add(4, "This code is C++", "Batch   video\nJobs")
        self.add(5, "Video", "jobs stopped")
        self.add(6, "字幕渲染", "Literal .* in body")
        store.sync(self.db, {}, {})
        data = self.read(rule("ai","aI", exclude=["image"]), rule("cn","渲染"),
                         rule("literal",".*","C++"), rule("phrase","VIDEO jobs"))
        self.assertEqual([[data["evidence"][i]["url"] for i in result["ids"]]
                          for result in data["results"]],
                         [[ISSUE+"2"], [ISSUE+"6"], [ISSUE+"6", ISSUE+"4"], [ISSUE+"4"]])
        self.assertEqual(len(data["evidence"]), 3)
        self.assertFalse(any(r["cost"] for r in data["evidence"].values()))

    def test_hits_keep_first_three_original_terms_per_rule_and_current_match_only(self):
        self.add(1, "AI字幕", "Batch video jobs")
        self.add(2, "AI skip")
        self.add(3, "字幕", age=7)
        store.sync(self.db, {}, {})
        data = self.read(rule("many", "missing", "JoBs", "字幕", "ＡＩ", "batch", exclude=["skip"]),
                         rule("phrase", "Batch   VIDEO"), rule("empty", "absent"))
        many, phrase, empty = data["results"]
        key, = many["ids"]
        self.assertEqual(many["previous"], 1)
        self.assertEqual(many["hits"], {key: ["JoBs", "字幕", "ＡＩ"]})
        self.assertEqual(phrase["hits"], {key: ["Batch   VIDEO"]})
        self.assertEqual(empty["hits"], {})

    def test_topic_tracks_singletons_and_missing_rules_are_independent(self):
        self.add(1, "Cannot batch translate subtitles")
        self.add(2, "Bulk translation of subtitles", age=8)
        store.sync(self.db, {}, {})
        current = rule("watch", domain=VIDEO, topic=VIDEO+"/subtitle-batch")
        missing = rule("old", domain=VIDEO, topic=VIDEO+"/no-longer-supported")
        data = self.read(missing, current)
        old, active = data["results"]
        self.assertNotIn("hits", active)
        self.assertNotIn("hits", old)
        self.assertTrue(old["missing"])
        self.assertEqual(old["ids"], [])
        self.assertEqual(len(active["ids"]), 1)
        self.assertEqual(active["previous"], 1)
        self.assertEqual(overview.read(self.db, TODAY, days=7)["groups"], [])
        full = self.read(current, days=30)
        overview_topic, = overview.read(self.db, TODAY)["groups"]
        self.assertEqual(set(full["results"][0]["ids"]), set(overview_topic["ids"]))

    def test_url_winner_cost_ignore_revision_and_private_fields(self):
        self.add(1, "Raw video")
        self.add(2, "Second video")
        self.add(3, "Ignored video")
        ledger = dict(needs=[dict(source="GitHub", topic="Video", url=ISSUE+"1/",
                                  date=str(TODAY), note="视频字幕", pay="愿考虑付费")])
        store.sync(self.db, ledger, {})
        ids = {url: key for key, url in self.db.execute("SELECT id,url FROM observation_current")}
        second = ids[ISSUE+"2"]
        store.review(self.db, second, "user", "research", "PRIVATE_NOTE", revision=1)
        store.review(self.db, ids[ISSUE+"3"], "user", "ignored", "PRIVATE_NOTE", revision=1)
        store.save_analysis(self.db, second, "local", "1", result=dict(
            summary="关键帧", payment="自述已有支出，待核实", scenario="OTHER_FIELD",
            problem="", alternative="导出后手动核对", tags=[]))
        self.db.execute("INSERT INTO private_notebooks VALUES ('interviews',1,'PRIVATE_NOTE',NULL,NULL)")
        before = self.db.total_changes
        data = self.read(rule("both","video"), rule("secret","PRIVATE_NOTE","OTHER_FIELD","付费"),
                         rule("first","关键帧"))
        self.assertEqual(self.db.total_changes, before)
        self.assertNotIn("PRIVATE_NOTE", json.dumps(data))
        self.assertNotIn("OTHER_FIELD", json.dumps(data))
        both, secret, summary = data["results"]
        self.assertEqual(set(both["ids"]), {second, ids[ISSUE+"1/"]})
        self.assertEqual(secret["ids"], [])
        self.assertEqual(summary["ids"], [second])
        self.assertEqual(summary["hits"], {second: ["关键帧"]})
        self.assertTrue(all(r["cost"] for r in data["evidence"].values()))
        self.assertEqual(data["evidence"][ids[ISSUE+"1/"]]["payment"], "intent")
        old = data["evidence"][second]
        self.assertEqual(old["payment"], "reported")
        self.assertEqual(old["alternative"], "导出后手动核对")
        self.assertEqual(old["fingerprint"], store.get_item(self.db, second)["fingerprint"])
        self.db.execute("UPDATE leads SET title='Video changed' WHERE url=?", (ISSUE+"2",))
        store.sync(self.db, ledger, {})
        fresh = self.read(rule("a","video"))["evidence"][second]
        self.assertNotEqual(old["fingerprint"], fresh["fingerprint"])
        self.assertFalse(fresh["cost"])
        self.assertEqual(fresh["payment"], "")
        self.assertEqual(fresh["alternative"], "")
        self.assertEqual(fresh["summary"], "")

    def test_rule_and_request_limits(self):
        base = rule("ok", "👁"*24)
        self.assertTrue(monitor.valid_rule(base))
        for update in (dict(id="__proto__"), dict(id="constructor"), dict(id="prototype"),
                       dict(id="x"*81), dict(include=[]), dict(exclude=["x"]*13),
                       dict(include=["a"]*13), dict(include=["👁"*25]), dict(exclude=["a\x9f"]),
                       dict(include=[" text"]), dict(include=["\ufefftext"]), dict(exclude=["foo\n"]),
                       dict(domain="bad"), dict(domain=[]), dict(include=["\udc00"]),
                       dict(include=[""]), dict(name="not in this endpoint"), dict(topic=VIDEO+"/topic"),
                       dict(topic=VIDEO+"/topic", domain="音频与语音", include=[])):
            self.assertFalse(monitor.valid_rule({**base, **update}), update)
        for data in [[], {}, dict(days=30, rules=[]), dict(days=7.0, rules=[base]),
                     dict(days=7, rules=[base,base]), dict(days=8, rules=[base]),
                     dict(days=30, rules=[dict(base,id=str(n)) for n in range(31)])]:
            with self.assertRaises(ValueError):
                monitor.read(self.db, TODAY, data, root=self.root)

    def test_guarded_post_only_and_size_limit(self):
        self.add(1, "Video editing")
        store.sync(self.db, {}, {})
        self.db.commit()
        payload = json.dumps(dict(days=7, rules=[rule("a", "private-phrase", "ViDEO")])).encode()
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(payload))
        request = SimpleNamespace(path="/api/monitor", headers=headers, rfile=BytesIO(payload),
                                  local=lambda: True, send=lambda status, data: status)
        self.assertEqual(Dashboard.do_POST(request), 403)
        self.assertEqual(api.get(self.root, "/api/monitor")[0], 404)
        with patch.object(api, "datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 24, 0, 1, tzinfo=TZ)
            code, response = api.post(request, self.root)
            clock.now.assert_called_once_with(TZ)
            self.assertEqual(code, 200)
            self.assertEqual(response["end"], str(TODAY))
            self.assertNotIn("private-phrase", json.dumps(response))
            result, = json.loads(json.dumps(response))["results"]
            self.assertEqual(result["hits"], {str(result["ids"][0]): ["ViDEO"]})
        headers.replace_header("Content-Length", str(monitor.MAX_REQUEST + 1))
        request.rfile = BytesIO(payload)
        self.assertEqual(api.post(request, self.root)[0], 400)
        self.assertEqual(request.rfile.tell(), 0)
