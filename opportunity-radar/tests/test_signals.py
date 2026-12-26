"""Fixtures for the local prioritisation heuristics. No network or database."""
from copy import deepcopy
from datetime import date, timedelta
import unittest

from backend.signals import build


DAY = date(2026, 12, 24)


def issue(i, text, *, age=0, domain="视频与剪辑", **fields):
    row = dict(id=i, date=str(DAY - timedelta(days=age)), domain=domain,
               source="GitHub", kind="GitHub 议题", url=f"https://github.com/test/video/issues/{i}",
               title=text, excerpt="", stage="pending", analysis=None)
    return {**row, **fields}


def factors(group):
    return {f["label"]: f["points"] for f in group["factors"]}


class Suggestions(unittest.TestCase):
    def test_same_task_across_languages_and_dates(self):
        rows = [issue(1, "I cannot batch translate subtitles", age=6),
                issue(2, "字幕排版与交付", age=7, kind="需求证据",
                      excerpt="事实摘要 · 希望批量翻译\n费用证据 · 未核实付费"),
                issue(3, "I cannot translate subtitles"), issue(4, "batch subtitles"),
                issue(5, "批量翻译字幕的新问题", age=-1), issue(6, "字幕批量翻译失败", stage="ignored"),
                issue(7, "工具宣传批量翻译字幕", kind="产品发布")]
        before = deepcopy(rows)
        group, = build(rows, DAY)
        self.assertEqual(rows, before)
        self.assertEqual(group["ids"], [1, 2])
        self.assertEqual(factors(group), {"重复出现": 12, "来源广度": 0, "费用线索": 0,
                                           "任务受阻": 10, "近期出现": 5})
        self.assertEqual(group["score"], 27)
        self.assertEqual(sum(f["maximum"] for f in group["factors"]), 100)

    def test_story_thread_and_duplicate_text(self):
        a = issue(1, "A different story", source="Hacker News", kind="公开讨论",
                  url="https://news.ycombinator.com/item?id=1", excerpt="Batch translation for subtitles")
        b = {**a, "id": 2, "excerpt": "I cannot translate subtitles in batches",
             "url": "https://news.ycombinator.com/item?id=2"}
        self.assertFalse(build([a, b], DAY))
        self.assertFalse(build([a, {**b, "title": "Revised headline", "url": a["url"]}], DAY))
        self.assertFalse(build([a, {**b, "title": "Another story", "excerpt": "batch TRANSLATION  for subtitles"}], DAY))
        self.assertFalse(build([a, {**b, "title": "Subtitle batch translation", "excerpt": "I like it"}], DAY))
        self.assertEqual(len(build([a, {**b, "title": "Another story"}], DAY)), 1)
        c = issue(3, "字幕批量翻译失败", source="Reddit", url="https://www.reddit.com/r/test/comments/1/msg/")
        d = {**c, "id": 4, "title": "希望批量翻译字幕", "url": c["url"] + "abc/"}
        self.assertFalse(build([c, d], DAY))

    def test_duplicate_issue_and_one_repo_daily_cap(self):
        a = issue(1, "Cannot use editor because of hardcoded English", domain="AI 与自动化")
        b = issue(2, "Workflow editor contains hardcoded English", domain="AI 与自动化")
        same_thread = {**b, "url": a["url"] + "#comment-2"}
        self.assertFalse(build([a, same_thread], DAY))
        another_copy = {**a, "id": 3, "url": a["url"] + "3", "excerpt": "more context"}
        group, = build([a, b, another_copy], DAY)
        self.assertEqual(group["ids"], [3, 2])
        self.assertEqual(group["score"], 6 + 10 + 5)
        self.assertIn("合并计分", group["caveat"])

    def test_avoid_weak_matches_from_templates_and_archive_titles(self):
        a = issue(1, "PDF editor loses Chinese text", domain="文档与数据")
        b = issue(2, "Print option disappears in PDF editor", domain="文档与数据")
        self.assertFalse(build([a, b], DAY))
        c = issue(3, "显存与速度", kind="需求证据", excerpt="事实摘要 · CPU 占用高")
        d = issue(4, "导入模型后显存占用过高")
        self.assertFalse(build([c, d], DAY))

    def test_money_only_from_structured_evidence(self):
        rows = [issue(1, "Cost $19 for batch subtitle translation",
                      analysis={"payment": "paid $19"}, excerpt="费用证据 · 愿考虑付费"),
                issue(2, "字幕排版与交付", kind="需求证据", age=10,
                      excerpt="事实摘要 · 批量翻译价格未知\n费用证据 · 未核实付费")]
        self.assertEqual(factors(build(rows, DAY)[0])["费用线索"], 0)
        rows[1]["excerpt"] = "事实摘要 · 希望批量翻译\n费用证据 · 愿考虑付费"
        group, = build(rows, DAY)
        self.assertEqual(factors(group)["费用线索"], 10)
        self.assertEqual(group["ids"][0], 2)
        rows[0]["analysis"] = {"payment": "自述已有支出，待核实"}
        self.assertEqual(factors(build(rows, DAY)[0])["费用线索"], 20)

    def test_topic_stable_across_filters_and_no_cross_domain_groups(self):
        a = issue(1, "Queue overnight jobs")
        b = issue(2, "批量排队", domain="AI 与自动化")
        self.assertFalse(build([a, b], DAY))
        rows = [a, b, issue(3, "Cannot resume batch jobs", age=4),
                issue(4, "批量任务中断", domain=b["domain"], source="Reddit",
                      url="https://www.reddit.com/r/test/comments/ab/task/")]
        result = build(rows, DAY)
        self.assertEqual(result, build(rows[::-1], DAY))
        self.assertEqual(len({g["key"] for g in result}), 2)
        self.assertGreater(result[0]["score"], result[1]["score"])
        for group in result:
            selected = [x for x in rows if x["domain"] == group["domain"]]
            self.assertEqual(build(selected, DAY), [group])

    def test_caps_even_with_many_recent_reports(self):
        reports = [issue(i, "字幕排版与交付", age=i, source=("Reddit", "Hacker News", "GitHub")[i % 3],
                         kind="需求证据", excerpt=f"事实摘要 · 第 {i} 处字幕烧录失败\n费用证据 · 已有支出",
                         url=f"https://example.org/topic/{i}") for i in range(7)]
        group, = build(reports, DAY)
        self.assertEqual(group["score"], 100)
        self.assertTrue(all(f["maximum"] == f["points"] for f in group["factors"]))
