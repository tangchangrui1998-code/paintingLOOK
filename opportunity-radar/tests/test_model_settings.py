"""Exercise the settings lifecycle with isolated profiles and synthetic model responses."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend import ai, config
from backend.common import run_lock
from backend.web import model_settings as settings
from tests.test_provider import ACTIVE, DRAFT, KEY


CUSTOM = dict(provider="custom", model=ACTIVE["model"], base_url=ACTIVE["base_url"])
TEST = dict(CUSTOM, action="test", key=KEY)


class TestModelSettings(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / config.PROFILE
        self.addCleanup(settings._discard, self.root)
        self.legacy = self.mock("backend.config.deepseek_key", return_value="synthetic-legacy-only")
        self.analyze = self.mock("backend.ai.analyze")

    def mock(self, name, **kwargs):
        context = patch(name, **kwargs)
        self.addCleanup(context.stop)
        return context.start()

    def change(self, body, status=200):
        code, response = settings.change(self.root, body)
        self.assertEqual(code, status, response)
        self.assertNotIn(KEY, json.dumps(response))
        self.assertNotIn(self.legacy.return_value, json.dumps(response))
        if status != 200:
            self.assertEqual(set(response), {"error"})
        return response

    def test_test_and_enable_are_separate_single_use_operations(self):
        config._save(self.root, DRAFT)
        result = self.change(TEST)
        self.assertEqual(set(result), {"ticket"})
        self.analyze.assert_called_once()
        sample = self.analyze.call_args.args[0]
        self.assertIn("fictional", sample["excerpt"])
        self.assertEqual(self.analyze.call_args.kwargs,
                         {"provider": config.parse_profile(ACTIVE), "attempts": 1})
        self.assertEqual(json.loads(self.path.read_text()), DRAFT)
        self.assertNotIn(KEY, self.path.read_text())
        self.legacy.assert_not_called()
        enable = dict(action="enable", **result)
        self.change(dict(enable, base_url=config.OFFICIAL), 400)
        self.change(dict(enable, ticket="wrong"), 409)
        (self.root / "other").mkdir()
        self.assertEqual(settings.change(self.root / "other", enable)[0], 409)
        with run_lock(self.root):
            self.change(enable, 409)
        saved = self.change(enable)
        self.assertTrue(saved["configured"])
        self.assertEqual(saved["base_url"], ACTIVE["base_url"].rstrip("/"))
        self.assertEqual(saved["model"], ACTIVE["model"])
        self.assertEqual(saved, settings.read(self.root))
        self.assertNotIn("base_url", config.load_provider(self.root).public())
        self.assertEqual(json.loads(self.path.read_text()), ACTIVE)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.change(enable, 409)
        self.analyze.assert_called_once()
        paused = self.change({"action": "disable"})
        self.assertFalse(paused["configured"])
        self.assertTrue(paused["draft"])
        self.assertNotIn("key", json.loads(self.path.read_text()))
        self.legacy.assert_not_called()

    def test_official_disable_overrides_legacy_key_without_reusing_it(self):
        current = settings.read(self.root)
        self.assertTrue(current["configured"])
        self.assertEqual(current["official_url"], config.OFFICIAL)
        self.assertEqual(current["official_model"], config.DEFAULT_MODEL)
        self.assertNotIn(self.legacy.return_value, json.dumps(current))
        self.assertFalse(self.change({"action": "disable"})["configured"])
        self.legacy.reset_mock()
        official = dict(TEST, provider="official", model=config.DEFAULT_MODEL, base_url=config.OFFICIAL)
        result = self.change(official)
        self.assertEqual(self.analyze.call_args.kwargs["provider"].key, KEY)
        self.assertTrue(self.change(dict(action="enable", **result))["configured"])
        self.legacy.assert_not_called()

    def test_drafts_pause_screening_without_saving_a_key_or_testing(self):
        config._save(self.root, ACTIVE)
        for url in (DRAFT["base_url"], ACTIVE["base_url"]):
            draft = self.change(dict(CUSTOM, action="draft", base_url=url))
            self.assertTrue(draft["draft"])
            self.assertFalse(draft["configured"])
            self.assertEqual(draft["requires_https"], url.startswith("http://"))
            self.assertNotIn("key", json.loads(self.path.read_text()))
        self.analyze.assert_not_called()
        self.legacy.assert_not_called()

    def test_invalid_input_never_tests_or_overwrites(self):
        config._save(self.root, ACTIVE)
        for body in ({}, {"action": "disable", "key": KEY}, dict(TEST, action="draft"),
                     dict(CUSTOM, action="test"), dict(TEST, provider="official"), dict(TEST, key=[]),
                     dict(TEST, base_url=DRAFT["base_url"]), dict(TEST, model=KEY),
                     dict(TEST, base_url="https://example.invalid/v1?key=" + KEY),
                     dict(TEST, base_url="https://example.invalid/" + KEY), dict(TEST, enabled=True)):
            self.change(body, 400)
        self.assertEqual(json.loads(self.path.read_text()), ACTIVE)
        self.analyze.assert_not_called()

    def test_failed_probes_do_not_echo_provider_errors_or_replace_profiles(self):
        config._save(self.root, DRAFT)
        self.analyze.side_effect = ai.AnalysisError(KEY)
        self.change(TEST, 502)
        self.assertEqual(json.loads(self.path.read_text()), DRAFT)
        self.assertNotIn(self.root, settings._PENDING)

    def test_expiry_replacement_and_intervening_saves_invalidate_tickets(self):
        first = self.change(TEST)
        second = self.change(TEST)
        self.change(dict(action="enable", **first), 409)
        with patch.object(settings.time, "monotonic", return_value=float("inf")):
            self.change(dict(action="enable", **second), 409)
        replacement = self.change(TEST)
        self.change(dict(CUSTOM, action="draft"))
        self.change(dict(action="enable", **replacement), 409)
        before_cli = self.change(TEST)
        config._save(self.root, DRAFT)
        self.change(dict(action="enable", **before_cli), 409)
        self.assertEqual(json.loads(self.path.read_text()), DRAFT)
