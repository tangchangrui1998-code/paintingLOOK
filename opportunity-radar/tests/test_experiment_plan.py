"""Manual experiment outcomes remain private and survive notebook restore."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend import database, notebooks


def experiment(**extras):
    return {"id": "exp", "name": "字幕打包", "url": "", "phase": "验证中", "trial": "核对字幕包", **extras}


def entry(**plan):
    return {"metric": "有效访谈人数", "target": 5, "due": "2028-02-29", "entries": [], **plan}


def record(**changes):
    return {"date": "2028-02-27", "count": 0, "note": "", **changes}


def review(**changes):
    return {"date": "2028-02-29", "decision": "调整方案", "note": "存在可用替代品", **changes}


class ExperimentPlanTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        database.initialize(self.root)

    def write(self, row, revision=0, action="save", **others):
        changes = {"experiments": {"revision": revision, "value": [row]}, **others}
        return notebooks.handle(self.root, dict(action=action, changes=changes))["revisions"]

    def read(self, action="read"):
        return notebooks.handle(self.root, {"action": action})["entries"]

    def test_legacy_save_progress_review_and_conflict(self):
        self.write(experiment())
        update = entry(entries=[record(), record(date="2028-02-28", count=6, note="🍵" * 100)])
        row = experiment(plan=update)
        self.assertEqual(self.write(row, 1), {"experiments": 2})
        with self.assertRaises(notebooks.Conflict):
            self.write(experiment(), 1)
        self.assertEqual(self.read()["experiments"]["value"], [row])
        done = experiment(plan={**update, "review": review(note="小结\n" + "x" * 797)})
        self.write(done, 2)
        self.assertEqual(self.read()["experiments"]["value"], [done])
        self.write(experiment(), 3, "restore")
        self.assertEqual(self.read("previous")["experiments"]["value"], [done])
        self.write(done, 4, "restore")
        self.assertEqual(self.read()["experiments"], {"revision": 5, "value": [done]})

    def test_malformed_plans_cannot_partially_overwrite_a_backup(self):
        self.write(experiment())
        invalid = [None, [], {}, entry(target=0), entry(target=True), entry(target=2.2),
                   entry(target=1000001), entry(metric="线索数"), entry(due="2027-02-29"),
                   entry(due="2026-1-1"), entry(due=1), entry(extra=""), entry(entries={}),
                   entry(entries=[record(), record()]), entry(entries=[record(date="2028-03-01"), record()]),
                   entry(entries=[record()], review=review(date="2028-01-01"))]
        invalid.extend(entry(entries=[item]) for item in [
            None, record(count=False), record(count=-1), record(count=1000001), record(count="3"),
            record(date="2028-02-30"), record(note=1), record(note="🍵"*101),
            record(note="\x00"), record(note="\udfff"), record(extra=1)])
        invalid.extend(entry(review=item) for item in [
            None, review(date=""), review(decision="已成交"), review(note="\n "),
            review(note="\uFEFF"), review(note="x"*801), review(extra={})])
        for plan in invalid:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                self.write(experiment(plan=plan), 1, "restore", interviews={"revision": 0, "value": []})
        self.assertEqual(self.read(), {"experiments": {"revision": 1, "value": [experiment()]}})
        self.assertEqual(self.read("previous"), {})

    def test_targets_do_not_infer_phase_or_sales(self):
        for i, metric in enumerate(("有效访谈人数", "确认损失人数", "实际试用人数", "接受试价人数", "实付订单数")):
            plan = entry(metric=metric, entries=[record(count=1000000)], target=1000000)
            self.write(experiment(plan=plan), i)
            row, = self.read()["experiments"]["value"]
            self.assertEqual(row, experiment(plan=plan))
            self.assertNotIn("sales", row)
            self.assertNotIn("review", row["plan"])
