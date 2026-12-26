"""Exercise the runner without recursively running tests or launching browsers."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import check


class RunnerTests(TestCase):
    def test_optional_local_cache_and_explicit_overrides(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp)
            env, runtime = check.runtime(root)
            self.assertEqual(runtime, "node")
            self.assertNotIn("PLAYWRIGHT_BROWSERS_PATH", env)
            local = root / ".test-tools"
            (local / "browsers").mkdir(parents=True)
            (local / "node22").touch()
            env, runtime = check.runtime(root)
            self.assertEqual(runtime, str(local / "node22"))
            self.assertEqual(env["PLAYWRIGHT_BROWSERS_PATH"], str(local / "browsers"))
            self.assertIn(str(local / "node_modules"), env["NODE_PATH"].split(os.pathsep))
            with patch.dict(os.environ, PLAYWRIGHT_BROWSERS_PATH="/pinned", RADAR_NODE22="/selected"):
                env, runtime = check.runtime(root)
                self.assertEqual((runtime, env["PLAYWRIGHT_BROWSERS_PATH"]), ("/selected", "/pinned"))

    def run_check(self, *args):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            code = check.main(args)
        return code, output.getvalue()

    def test_dry_run_does_not_spawn_or_copy(self):
        with patch("check.subprocess.run") as run, patch("check.legacy_copy") as copy:
            code, text = self.run_check("--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("unittest discover -s tests", text)
        self.assertIn("npm run build", text)
        self.assertIn("radar.py index", text)
        self.assertIn("test_followup.cjs", text)
        run.assert_not_called()
        copy.assert_not_called()

    def test_subset_order_and_node_override(self):
        with patch.dict(os.environ, RADAR_NODE22="/my tools/node"), patch("check.subprocess.run") as run:
            code, _ = self.run_check("--only", "translation", "build")
        self.assertEqual(code, 0)
        build, translation = run.call_args_list
        self.assertEqual(build.kwargs["cwd"], check.ROOT / "frontend")
        self.assertEqual(build.kwargs["env"]["npm_config_offline"], "true")
        self.assertEqual(translation.args[0], ["/my tools/node", "--experimental-strip-types",
                                              "--test", "tests/test_translation.mjs"])

    def test_failed_legacy_step_stops_and_cleans_up(self):
        with patch("check.legacy_copy") as copy, patch("check.subprocess.run") as run:
            run.side_effect = [None, CalledProcessError(1, "fake")]
            code, output = self.run_check("--only", "legacy")
        self.assertEqual(code, 1)
        self.assertIn("检查失败 · 旧版 research", output)
        directory = copy.call_args.args[1]
        self.assertNotEqual(directory, check.ROOT)
        self.assertFalse(directory.exists())
        self.assertEqual([call.kwargs["cwd"] for call in run.call_args_list], [directory, directory])

    def test_copy_never_follows_links_or_copies_local_state(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "source"
            dest = root.parent / "copy"
            files = ["data/test.json", "reports/index.html", "frontend/node_modules/test.js",
                     "intel/private/notes", "intel/.env", "intel/db.sqlite-wal", "backend/reports/test.py"]
            for name in files:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture")
            (root / "intel/link").symlink_to(root / "data/test.json")
            names = "\0".join(files + ["intel/link", "backend/deleted.py", ""]).encode()
            with patch("check.subprocess.check_output", return_value=names):
                check.legacy_copy(root, dest)
            self.assertEqual([p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()],
                             ["backend/reports/test.py"])
