"""The comparison API uses local snapshots and a temporary, synthetic review index."""
from datetime import date, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlencode

from backend import database, store
from backend.common import TZ
from backend.store import comparison
from backend.web import api


DAY = date(2026, 12, 24)
VIDEO = "视频与剪辑"
DOCS = "文档与数据"
REPO = "https://github.com/example/demo"
LINK = "https://example.org/review?item=1#feedback"


def product(**replace):
    record = dict(name="Studio X", group="视频", price="基础版", feature="剪辑", url=REPO,
                  complaint="有等待", review=LINK, alternative="手工剪辑")
    return dict(record, **replace)


class ComparisonTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.folder = self.root / "intel/products"
        self.folder.mkdir(parents=True)
        database.initialize(self.root)
        session = database.session(self.root)
        self.db = session.__enter__()
        self.addCleanup(session.__exit__, None, None, None)

    def archive(self, day, *records):
        (self.folder / (day + ".jsonl")).write_text(
            "".join(json.dumps(list(r.values())) + "\n" for r in records), encoding="utf-8")

    def lead(self, url, title="video", excerpt="", day=str(DAY)):
        self.db.execute("INSERT INTO leads VALUES (?,?,?,?,?,?,?,?)",
                        (url, "GitHub", day, title, excerpt, "", day, day))

    def read(self, scope="all"):
        before = self.db.total_changes
        result = comparison.read(self.db, DAY, scope, root=self.root)
        self.assertEqual(self.db.total_changes, before)
        return result

    def test_snapshot_provenance_changes_and_future_records(self):
        old = product()
        current = product(url="https://example.org/new", price="", feature="剪辑以及导出",
                          complaint="导出慢", review="https://example.org/review/2", alternative="脚本")
        self.archive("2026-12-20", old)
        self.archive("2026-12-22", old)
        self.archive(str(DAY), current)
        self.archive("2026-12-25", product(price="FUTURE"))
        self.lead(LINK)
        store.sync(self.db, dict(products=[dict(current, recorded=str(DAY))]), {})
        data = self.read()
        self.assertNotIn("FUTURE", json.dumps(data))
        card, = data["products"]
        self.assertEqual(card["price"], "")
        self.assertEqual(card["match_total"], 1)
        self.assertEqual(card["matches"][0]["reason"], "反馈来源链接一致")
        self.assertEqual(card["reference"]["title"], old["name"])
        changes = {row["field"]: row for row in data["changes"]}
        self.assertEqual(set(changes), {"价格", "功能", "反馈", "替代方案"})
        self.assertEqual(changes["反馈"]["old_url"], LINK)
        self.assertEqual(changes["反馈"]["url"], current["review"])
        self.assertEqual(changes["价格"]["url"], current["url"])
        self.assertEqual(changes["价格"]["old_url"], REPO)
        self.assertEqual(changes["价格"]["old_date"], "2026-12-22")
        self.assertEqual(changes["价格"]["new"], "")

    def test_link_priority_distinct_urls_qualified_names_and_source_scope(self):
        self.archive(str(DAY), product(), product(name="Captions", url="https://captions.ai",
                                                review="", complaint=""))
        self.lead(REPO + "/issues/9", "Studio X")
        self.lead(REPO + "-plugin/issues/9", "captions lost", "captions · enable subtitles")
        self.lead(REPO.replace("example", "duplicate") + "/issues/9", "Studio XP captions")
        self.lead("https://example.org/1", "Editing with ＳＴＵＤＩＯ  X today")
        self.lead("https://example.org/2", "Partial", "导出使用了Studio X工具和Captions.ai")
        self.lead("https://example.org/3", "Studio X", day="2026-12-25")
        self.lead("https://example.org/review?item=1#another")
        self.lead(LINK, day="2025-12-21")
        need = dict(url=REPO + "/issues/9/", date=str(DAY), topic="视频", source="GitHub",
                    note="用户报告的反例", pay="已有支出")
        store.sync(self.db, dict(needs=[need]), {})
        data = self.read()
        studio, captions = data["products"]
        self.assertEqual(studio["match_total"], 4)
        self.assertEqual([m["reason"] for m in studio["matches"][:2]],
                         ["反馈来源链接一致", "同一 GitHub 仓库"])
        self.assertEqual(captions["match_total"], 1)
        self.assertEqual(len(data["evidence"]), 4)
        self.assertEqual(data["evidence"][studio["matches"][1]["id"]]["payment"], "expense")
        self.assertEqual(data["evidence"][captions["matches"][0]["id"]]["url"], "https://example.org/2")

    def test_projection_never_reuses_stale_reviews_or_private_fields(self):
        self.archive(str(DAY), product())
        url = REPO + "/issues/5"
        self.lead(url)
        unrelated = "https://github.com/other/tool/issues/1"
        self.lead(unrelated)
        store.sync(self.db, dict(products=[dict(product(), recorded=str(DAY))]), {})
        ids = {row["url"]: row["id"] for row in self.db.execute("SELECT id,url FROM observation_current")}
        store.review(self.db, ids[url], "user", "research", "PRIVATE", revision=1)
        store.review(self.db, ids[REPO], "codex", "watch", "PRIVATE", revision=1)
        draft = dict(scenario="PRIVATE", problem="PRIVATE", payment="未提及", tags=[])
        store.save_analysis(self.db, ids[url], "local", "1", result=dict(
            draft, summary="用户反馈", alternative="手工排序"))
        store.save_analysis(self.db, ids[unrelated], "local", "1",
                            result=dict(draft, summary="Studio X", alternative="用 Studio X 处理"))
        self.db.execute("INSERT INTO private_notebooks VALUES ('interviews',1,'PRIVATE',NULL,NULL)")
        data = self.read(VIDEO)
        self.assertNotIn("PRIVATE", json.dumps(data))
        self.assertEqual(set(data["evidence"]), {ids[url]})
        self.assertEqual(data["evidence"][ids[url]]["alternative"], "手工排序")
        for ref in (data["products"][0]["reference"], data["evidence"][ids[url]]):
            original = store.get_item(self.db, ref["observation"])
            for field in ("identity", "title", "revision", "fingerprint", "url"):
                self.assertEqual(ref[field], original[field])
        self.archive(str(DAY), product(price="修订价"))
        self.assertNotIn("reference", self.read()["products"][0])
        store.set_domain(self.db, ids[REPO], DOCS, 1)
        self.assertFalse(self.read(VIDEO)["products"])
        self.assertFalse(self.read(DOCS)["evidence"])
        store.set_domain(self.db, ids[url], DOCS, 1)
        self.assertEqual(len(self.read(DOCS)["evidence"]), 1)
        store.review(self.db, ids[url], "user", "ignored", "", revision=1)
        self.assertFalse(self.read()["evidence"])
        store.review(self.db, ids[REPO], "user", "ignored", "", revision=1)
        self.assertFalse(self.read()["products"])

    def test_limit_applies_after_sorting(self):
        self.archive(str(DAY), product())
        for number in range(44):
            self.lead(REPO + "/issues/" + str(number), day="2026-12-22")
        latest = REPO + "/issues/99"
        self.lead(latest)
        store.sync(self.db, {}, {})
        result = self.read()
        card, = result["products"]
        self.assertEqual(card["match_total"], 45)
        self.assertEqual(len(card["matches"]), 40)
        self.assertEqual(len(result["evidence"]), 40)
        self.assertEqual(result["evidence"][card["matches"][0]["id"]]["url"], latest)

    def test_selected_review_must_already_match_and_replaces_only_last_slot(self):
        self.archive(str(DAY), product())
        for number in range(42):
            self.lead(REPO + "/issues/" + str(number))
        older = REPO + "/issues/80"
        other = "https://example.org/unrelated"
        self.lead(older, day="2026-12-20")
        self.lead(other)
        store.sync(self.db, {}, {})
        ids = {row["url"]: row["id"] for row in self.db.execute("SELECT id,url FROM observation_current")}
        base = self.read(VIDEO)
        prior = base["products"][0]["matches"]
        self.assertNotIn(ids[older], base["evidence"])

        def get(key):
            with patch.object(api, "datetime") as clock:
                clock.now.return_value = datetime(2026, 12, 24, 0, 5, tzinfo=TZ)
                query = urlencode(dict(domain=VIDEO, observation=key))
                status, result = api.get(self.root, "/api/comparison?" + query)
            self.assertEqual(status, 200)
            return result

        selected = get(ids[older])
        match, = selected["products"]
        self.assertEqual(match["match_total"], 43)
        self.assertEqual(len(match["matches"]), 40)
        self.assertEqual(match["matches"][:-1], prior[:-1])
        self.assertEqual(match["matches"][-1]["id"], ids[older])
        self.assertEqual(set(selected["evidence"]), ({m["id"] for m in prior[:-1]} | {ids[older]}))
        self.assertEqual(selected["evidence"][ids[older]]["url"], older)
        self.assertEqual(get(prior[0]["id"]), base)
        self.assertEqual(get(ids[other]), base)
        self.assertEqual(get(2**63-1), base)
        store.set_domain(self.db, ids[older], DOCS, 1)
        self.assertNotIn(ids[older], get(ids[older])["evidence"])
        store.set_domain(self.db, ids[older], VIDEO, 1)
        store.review(self.db, ids[older], "user", "ignored", "", revision=1)
        self.assertNotIn(ids[older], get(ids[older])["evidence"])

    def test_endpoint_scope_and_invalid_queries(self):
        base = "/api/comparison"
        self.archive(str(DAY), product())
        with patch.object(api, "datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 24, 0, 5, tzinfo=TZ)
            status, result = api.get(self.root, base)
            self.assertEqual(status, 200)
            self.assertEqual(result["today"], str(DAY))
            self.assertEqual(len(result["products"]), 1)
            clock.now.assert_called_once_with(TZ)
            status, result = api.get(self.root, base + "?" + urlencode(dict(domain=DOCS)))
            self.assertEqual(status, 200)
            self.assertEqual((result["products"], result["changes"], result["evidence"]), ([], [], {}))
        self.assertEqual(api.get(self.root, base + "?observation=1")[0], 200)
        for query in ("domain=all&domain=all", "domain=", "domain=%20", "domain=fake", "sort=name", "domain",
                      "observation=1&observation=2", "domain=all&observation=1&observation=1", "observation=",
                      "observation=%20", "observation=0", "observation=01", "observation=-1", "observation=+1",
                      "observation=1.0", "observation=1e3", "observation=１", "observation=9223372036854775808",
                      "observation=10000000000000000000"):
            with self.subTest(query=query):
                self.assertEqual(api.get(self.root, base + "?" + query)[0], 400)
        with self.assertRaises(ValueError):
            self.read("unknown")

    def test_invalid_archives_do_not_expose_any_rows(self):
        for records in [(product(name=""),), (product(complaint=""),), (product(review=""),),
                        (product(url="javascript:alert(1)"),), (product(review="https://user@s.test/a"),),
                        (product(url="https://example.org:invalid"),), (product(), product())]:
            with self.subTest(records=records):
                self.archive("2020-01-01", *records)
                status, data = api.get(self.root, "/api/comparison?domain=all")
                self.assertEqual(status, 503)
                self.assertEqual(set(data), {"error"})
        self.archive("2020-01-01", product())
        self.archive("2020-02-31", product())
        self.assertEqual(api.get(self.root, "/api/comparison?domain=all")[0], 503)
