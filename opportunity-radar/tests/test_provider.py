"""In-memory remote responses and isolated profile files. Never use live keys."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend import ai, config
from tests.test_ai import completion, FACTS, ITEM, KEY


DRAFT = dict(provider="custom", protocol="openai-completions", enabled=False,
             model="demo/flash-version", base_url="http://192.0.2.44:4001/v1")
ACTIVE = dict(DRAFT, base_url="https://example.invalid:443/gateway/v1/", enabled=True, key=KEY)


class TestProvider(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / config.PROFILE
        self.legacy = self.mock("backend.config.deepseek_key", return_value="fake-official-only")
        self.https = self.mock("backend.ai.deepseek.http.client.HTTPSConnection")
        self.connection = self.https.return_value
        self.response = self.connection.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.read.return_value = completion()
        self.response.getheader.return_value = None
        self.mock("backend.config.sys.stdin.isatty", return_value=True)
        self.prompt = self.mock("backend.config.getpass.getpass", return_value=KEY)

    def mock(self, target, **options):
        p = patch(target, **options)
        self.addCleanup(p.stop)
        return p.start()

    def interact(self, *answers):
        with patch("builtins.input", side_effect=answers), redirect_stdout(StringIO()) as output:
            code = config.configure(self.root)
        self.assertNotIn(KEY, output.getvalue())
        return code

    def test_http_draft_stays_inactive_and_shadows_legacy(self):
        self.assertEqual(self.interact("1", DRAFT["base_url"], DRAFT["model"], "yes"), 0)
        self.assertEqual(json.loads(self.path.read_text()), DRAFT)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.legacy.reset_mock()
        channel = config.load_provider(self.root)
        self.assertEqual(channel.public(), dict(provider="custom", configured=False,
            draft=True, requires_https=True, model=DRAFT["model"]))
        with self.assertRaises(ai.AnalysisError) as caught:
            ai.analyze(ITEM, provider=channel)
        self.assertEqual(caught.exception.code, "not_configured")
        self.prompt.assert_not_called()
        self.https.assert_not_called()
        self.legacy.assert_not_called()

    def test_no_stale_channel_when_config_is_invalid(self):
        config._save(self.root, DRAFT)
        for change in [
            {"base_url": DRAFT["base_url"]}, {"base_url": "https://user:pass@example.invalid/v1"},
            {"base_url": "https://example.invalid/v1?key=x"}, {"base_url": "https://example.invalid/v1#x"},
            {"base_url": "https://example.invalid/v1/chat/completions"},
            {"base_url": "https://example.invalid:99999/v1"},
            {"base_url": "https://example.invalid/../v1"}, {"model": KEY}, {"model": "x"*101},
            {"provider": "official"}, {"protocol": "unknown"}, {"enabled": "true"},
        ]:
            self.path.write_text(json.dumps({**ACTIVE, **change}))
            result = config.load_provider(self.root)
            self.assertEqual(result.provider, "invalid")
            self.assertFalse(result.configured)
        self.path.write_text("broken json")
        self.assertFalse(config.load_provider(self.root).configured)
        self.path.write_text(json.dumps(ACTIVE))
        self.path.chmod(0o644)
        self.assertFalse(config.load_provider(self.root).configured)
        self.path.unlink()
        self.path.symlink_to(self.root / "no-file")
        self.assertFalse(config.load_provider(self.root).configured)
        self.legacy.assert_not_called()
        self.https.assert_not_called()

    def test_custom_path_and_model_only_for_bound_key(self):
        config._save(self.root, ACTIVE)
        channel = config.load_provider(self.root)
        self.assertTrue(channel.configured)
        self.assertEqual(ai.analyze(ITEM, provider=channel), FACTS)
        self.legacy.assert_not_called()
        self.https.assert_called_once_with("example.invalid:443", timeout=30)
        args, kwargs = self.connection.request.call_args
        self.assertEqual(args, ("POST", "/gateway/v1/chat/completions"))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer " + KEY)
        request = json.loads(kwargs["body"])
        self.assertEqual(request["model"], DRAFT["model"])
        self.assertNotIn("thinking", request)
        self.assertNotIn("response_format", request)
        for sensitive in (KEY, "example.invalid"):
            self.assertNotIn(sensitive, repr(channel))
            self.assertNotIn(sensitive, json.dumps(channel.public()))
            self.assertNotIn(sensitive, kwargs["body"].decode())

    def test_unconfirmed_probe_sends_nothing(self):
        config._save(self.root, DRAFT)
        self.assertEqual(self.interact("1", ACTIVE["base_url"], "", "no"), 0)
        self.https.assert_not_called()
        self.prompt.assert_not_called()
        self.assertEqual(json.loads(self.path.read_text()), DRAFT)

    def test_probe_error_and_declined_activation_keep_previous_draft(self):
        config._save(self.root, DRAFT)
        for status in (302, 403, 503, 200):
            self.response.status = status
            self.https.reset_mock()
            self.assertEqual(self.interact("1", ACTIVE["base_url"], "", "yes", "no"),
                             0 if status == 200 else 1)
            self.https.assert_called_once_with("example.invalid:443", timeout=30)
            self.assertEqual(json.loads(self.path.read_text()), DRAFT)
        self.legacy.assert_not_called()

    def test_successful_synthetic_probe_with_explicit_opt_in(self):
        config._save(self.root, DRAFT)
        self.assertEqual(self.interact("1", ACTIVE["base_url"], "", "yes", "yes"), 0)
        self.assertEqual(config.load_provider(self.root), config.parse_profile(ACTIVE))
        self.assertIn(b"fictional", self.connection.request.call_args.kwargs["body"])
        self.assertEqual(self.https.call_count, 1)
        self.legacy.assert_not_called()
