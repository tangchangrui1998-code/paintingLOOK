"""商机雷达 · 采集、初筛、独立审阅与离线导出。"""
import argparse
import json
import sqlite3
import sys

from . import ai, cn_outreach, cn_tracking, collection, config, database, domestic, dsh, pipeline, store, xianyu
from .collectors.domain_queries import focus
from .common import ROOT


def _parser():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name, title in (("collect", "拉取公开源、生成本机快照并初筛"),
                        ("analyze", "只处理尚未初筛或到期重试的记录")):
        cmd = actions.add_parser(name, help=title)
        cmd.add_argument("--limit", type=int, help="初筛上限 1–2000")
        if name == "collect":
            cmd.add_argument("--days", type=int, help="回溯 1–14 天")
            cmd.add_argument("--no-ai", action="store_true", help="只采集，跳过外部模型")
    actions.add_parser("index", help="离线同步观察库及本机快照")
    actions.add_parser("render", help="完成当日报告后更新导出")
    ingest = actions.add_parser("ingest", help="导入 DSH 采集的国内公开信源 JSON")
    ingest.add_argument("--file", required=True, help="JSON 文件路径；- 表示标准输入")
    targets = actions.add_parser("cn-targets", help="导入 DSH 核实的知乎/小红书回帖目标与中文草稿")
    targets.add_argument("--file", required=True, help="JSON 文件路径；- 表示标准输入")
    check = actions.add_parser("cn-check", help="导入 DSH 对知乎/小红书已发布内容的回复核查")
    check.add_argument("--file", required=True, help="JSON 文件路径；- 表示标准输入")
    actions.add_parser("cn-list", help="以 JSON 列出国内已登记内容、回复和最近核查")
    xy_check = actions.add_parser("xianyu-check", help="导入 DSH 读取的闲鱼宝贝公开数字快照")
    xy_check.add_argument("--file", required=True, help="JSON 文件路径；- 表示标准输入")
    actions.add_parser("xianyu-list", help="仅列出闲鱼核查链接与公开数字")
    sheet = actions.add_parser("dsh-tasks", help="读取当前国内任务单，可按计划触发、手动生成或回执")
    mode = sheet.add_mutually_exclusive_group()
    mode.add_argument("--due", action="store_true", help="按保存的计划检查到期任务")
    mode.add_argument("--generate", action="store_true", help="立即生成一张任务单")
    mode.add_argument("--done", type=int, help="确认此编号任务已完成")
    mode.add_argument("--skip", type=int, help="跳过此编号任务")
    actions.add_parser("configure-ai", help="在本机选择渠道、保存草稿或确认测试和启用")
    actions.add_parser("status", help="查看运行状态和数据量")
    history = actions.add_parser("history", help="查看原文修订、初筛和审阅历史")
    history.add_argument("id", type=int)
    queue = actions.add_parser("queue", help="只读查看观察和两位审阅者的意见")
    queue.add_argument("--stage", choices=["all", *store.STAGES], default="all")
    queue.add_argument("--ai", choices=["all", *store.AI_STATES], default="all")
    queue.add_argument("--source", default="all")
    queue.add_argument("--domain", choices=("all", *store.categories.DOMAINS),
                       help="默认使用本机关注领域，all 查看全部")
    queue.add_argument("--unreviewed-by", choices=store.REVIEWERS, help="只看此人尚未审阅的当前版本")
    queue.add_argument("--q", default="")
    queue.add_argument("--page", type=int, default=1)
    queue.add_argument("--size", type=int, default=10)
    review = actions.add_parser("review", help="给一条观察添加一位审阅者的意见")
    review.add_argument("id", type=int)
    review.add_argument("--revision", required=True, type=int)
    review.add_argument("--reviewer", required=True, choices=store.REVIEWERS)
    review.add_argument("--stage", required=True, choices=store.STAGES)
    review.add_argument("--note", required=True)
    return parser


def main():
    args = _parser().parse_args()
    try:
        if args.action == "dsh-tasks":
            database.initialize(ROOT)
            if args.due:
                pending = dsh.tick(ROOT)
            elif args.generate:
                pending = dsh.change(ROOT, {"action": "generate"})["pending"]
            elif args.done is not None or args.skip is not None:
                done = args.done is not None
                pending = dsh.change(ROOT, {"action": "done" if done else "skip",
                                            "id": args.done if done else args.skip})["pending"]
            else:
                pending = dsh.feed(ROOT)["pending"]
            print(json.dumps({"pending": pending}, ensure_ascii=False, indent=2))
            return 0
        if args.action == "configure-ai":
            return config.configure()
        if args.action == "ingest":
            records = domestic.load(args.file)
            result = pipeline.execute("ingest", records=records)
            print(result["summary"])
            return 0 if result["status"] == "ok" else 2
        if args.action == "cn-targets":
            targets = cn_outreach.load_file(args.file)
            cn_outreach.write_targets(ROOT, targets)
            counts = {}
            for target in targets:
                counts[target["platform"]] = counts.get(target["platform"], 0) + 1
            detail = " · ".join(f"{name} {n}" for name, n in counts.items())
            print(f"国内回帖目标 · {len(targets)} 条 · {detail}")
            return 0
        if args.action == "cn-check":
            checks = cn_tracking.load_file(args.file)
            database.initialize(ROOT)
            result = cn_tracking.record(ROOT, checks)
            print(f"国内跟踪核查 · {result['checked']} 条 · 新增回复 {result['added']} 条")
            return 0
        if args.action == "cn-list":
            database.initialize(ROOT)
            print(json.dumps(cn_tracking.inbox(ROOT), ensure_ascii=False, indent=2))
            return 0
        if args.action == "xianyu-check":
            checks = xianyu.load_file(args.file)
            database.initialize(ROOT)
            result = xianyu.record_checks(ROOT, checks)
            print(f"闲鱼核查 · {result['checked']} 条 · 已写入快照")
            return 0
        if args.action == "xianyu-list":
            database.initialize(ROOT)
            print(json.dumps(xianyu.public_feed(ROOT), ensure_ascii=False, indent=2))
            return 0
        if args.action in ("collect", "index", "render", "analyze"):
            if args.action == "analyze" and not ai.configured():
                print("请先在本机运行 python3 -B radar.py configure-ai。", file=sys.stderr)
                return 1
            result = pipeline.execute(args.action, days=getattr(args, "days", None),
                                      limit=getattr(args, "limit", None),
                                      use_ai=not getattr(args, "no_ai", False))
            print(result["summary"])
            return 0 if result["status"] == "ok" else 2

        with database.session() as db:
            if args.action == "status":
                result = pipeline.status(db)
            elif args.action == "history":
                result = store.history(db, args.id)
            elif args.action == "queue":
                result = store.list_items(db, args.stage, args.source, args.q,
                                          args.ai, args.page, args.size,
                                          unreviewed_by=args.unreviewed_by,
                                          domain=args.domain or focus(ROOT), root=ROOT)
            else:
                result = store.review(db, args.id, args.reviewer, args.stage, args.note,
                                      revision=args.revision)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except collection.InvalidSettings as exc:
        print(str(exc), file=sys.stderr)
    except dsh.Invalid as exc:
        print(str(exc), file=sys.stderr)
    except domestic.Invalid as exc:
        print("国内信源导入失败 · " + str(exc), file=sys.stderr)
    except cn_outreach.Invalid as exc:
        print("回帖目标导入失败 · " + str(exc), file=sys.stderr)
    except cn_tracking.Invalid as exc:
        print("回复核查导入失败 · " + str(exc), file=sys.stderr)
    except xianyu.Invalid as exc:
        print("闲鱼核查导入失败 · " + str(exc), file=sys.stderr)
    except store.RevisionConflict:
        print("原文已更新，请核对新版后再保存。", file=sys.stderr)
    except BlockingIOError:
        print("已有任务运行中，请稍后重试。", file=sys.stderr)
    except sqlite3.OperationalError:
        print("数据库不可用，请检查本地文件。首次使用请运行 radar.py index。", file=sys.stderr)
    except (ValueError, LookupError) as exc:
        print(f"请检查参数或数据 · {type(exc).__name__}", file=sys.stderr)
    except (OSError, RuntimeError) as exc:
        print(f"操作失败 · {type(exc).__name__}", file=sys.stderr)
    return 1
