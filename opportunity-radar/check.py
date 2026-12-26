"""Run the local test suites without installing dependencies or collecting data."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent
SUITES = ("python", "build", "translation", "workbench", "notebooks", "legacy")
LEGACY = ("research", "scout", "outreach", "followup")
LEGACY_INPUTS = ("backend", "frontend/legacy", "intel", "reviews", "research",
                 "radar.py", "serve.py", "validation.py", "dashboard.html", "followup.html",
                 *(f"tests/test_{name}.cjs" for name in LEGACY))


def legacy_copy(root, dest):
    # Copy working-tree contents, including new source files. Never copy the
    # live data/, reports/, dependencies or links into the disposable index.
    paths = subprocess.check_output(
        ["git", "ls-files", "-co", "--exclude-standard", "-z", "--", *LEGACY_INPUTS], cwd=root)
    for raw in paths.split(b"\0"):
        if not raw:
            continue
        relative = Path(os.fsdecode(raw))
        if (not relative.parts or relative.is_absolute() or relative.parts[0] in {"data", "reports"}
                or any(p.startswith(".") or p in {"node_modules", "private", "dist", "__pycache__"}
                       for p in relative.parts)
                or relative.suffix in {".key", ".pem", ".db"} or ".sqlite" in relative.name):
            continue
        src = root / relative
        if src.resolve() != src or not src.is_file():
            continue
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)


def commands(node22):
    yield "python", "后端", [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"]
    yield "build", "前端类型检查与构建", ["npm", "run", "build"]
    yield "translation", "浏览器翻译", [node22, "--experimental-strip-types", "--test", "tests/test_translation.mjs"]
    yield "workbench", "工作台", ["node", "tests/test_workbench.cjs"]
    yield "notebooks", "临时数据库与本机笔记", ["node", "tests/test_local_notebooks.cjs"]
    yield "legacy", "旧版临时索引", [sys.executable, "-B", "radar.py", "index"]
    for name in LEGACY:
        yield "legacy", f"旧版 {name}", ["node", f"tests/test_{name}.cjs"]


def runtime(root):
    """Keep local test tools optional and honor explicitly configured runtimes."""
    local = root / ".test-tools"
    env = dict(os.environ, npm_config_offline="true", npm_config_update_notifier="false",
               PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD="1", PYTHONDONTWRITEBYTECODE="1")
    # Legacy scripts live in a temporary directory outside the checkout.
    paths = [env.get("NODE_PATH"), str(root / "node_modules"), str(root / "frontend/node_modules"),
             str(local / "node_modules")]
    env["NODE_PATH"] = os.pathsep.join(filter(None, paths))
    if (local / "browsers").is_dir():
        env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(local / "browsers"))
    node = local / "node22"
    return env, env.get("RADAR_NODE22") or (str(node) if node.is_file() else "node")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="商机雷达本机回归。默认依次执行全部检查，首次失败即停止。",
        epilog="通过 RADAR_NODE22 指定支持 --experimental-strip-types 的 Node 可执行文件。"
               "单独运行工作台或笔记测试前，需已构建 frontend/dist。")
    parser.add_argument("--only", nargs="+", choices=SUITES, default=SUITES, help="只运行选定项目，保持默认顺序")
    parser.add_argument("--dry-run", action="store_true", help="只显示执行计划，不启动子进程")
    args = parser.parse_args(argv)
    env, node22 = runtime(ROOT)
    tasks = [step for step in commands(node22) if step[0] in args.only]
    legacy = None
    try:
        with ExitStack() as stack:
            for index, (suite, label, command) in enumerate(tasks, 1):
                where = {"build": "frontend", "legacy": "临时副本"}.get(suite, "项目目录")
                print(f"[{index}/{len(tasks)}] {label} · {where} · {shlex.join(command)}", flush=True)
                if args.dry_run:
                    continue
                if suite == "legacy" and legacy is None:
                    legacy = Path(stack.enter_context(TemporaryDirectory(prefix="radar-check-")))
                    legacy_copy(ROOT, legacy)
                cwd = {"build": ROOT / "frontend", "legacy": legacy}.get(suite, ROOT)
                subprocess.run(command, cwd=cwd, env=env, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"检查失败 · {label} · {error}", file=sys.stderr)
        if suite == "translation":
            print("请检查 RADAR_NODE22 是否指向支持 --experimental-strip-types 的 Node。", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(f"检查中断 · {label}", file=sys.stderr)
        return 130
    print(f"预览 {len(tasks)} 步，未执行" if args.dry_run else f"全部 {len(tasks)} 步检查通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
