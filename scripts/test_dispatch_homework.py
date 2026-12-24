import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import dispatch_homework as app

class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.webhooks = {f"DISCORD_WEBHOOK_URL_{channel}_{lang}": f"https://example.invalid/{channel}/{lang}"
                         for channel in ("HOMEWORK", "GENERAL", "FUN") for lang in ("HU", "SK")}

    def run_queue(self, entries, env, expected_error=None):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "homeworks.json"
            path.write_text(json.dumps(entries), encoding="utf-8")
            with patch.dict(os.environ, env, clear=True), patch.object(app.sys, "argv", ["dispatch", str(path)]), \
                 patch.object(app, "send_discord", return_value="test-id") as send, \
                 patch.object(app, "persist") as persist, contextlib.redirect_stdout(io.StringIO()):
                if expected_error:
                    with self.assertRaisesRegex(*expected_error):
                        app.main()
                    persist.assert_not_called()
                else:
                    app.main()
                return [call.args for call in send.call_args_list], [call.args[1] for call in persist.call_args_list]

    def entry(self, language, **kwargs):
        return {"id": "test-item", "language": language, "message": "@everyone test", "status": "pending",
                "send_at": "2020-01-01T10:00:00+01:00", **kwargs}

    def test_all_six_routes(self):
        for channel in ("homework", "general", "fun"):
            for lang in ("HU", "SK"):
                with self.subTest(channel=channel, lang=lang):
                    calls, writes = self.run_queue([self.entry(lang, channel=channel)], self.webhooks)
                    self.assertEqual(calls, [(self.webhooks[f"DISCORD_WEBHOOK_URL_{channel.upper()}_{lang}"], "@everyone test")])
                    self.assertEqual(writes[0][0]["status"], "sent")

    def test_legacy_record_defaults_to_homework(self):
        calls, _ = self.run_queue([self.entry("HU")], self.webhooks)
        self.assertEqual(calls[0][0], self.webhooks["DISCORD_WEBHOOK_URL_HOMEWORK_HU"])

    def test_missing_general_never_falls_back_to_homework(self):
        env = self.webhooks | {"DISCORD_WEBHOOK_URL_GENERAL_SK": ""}
        calls, _ = self.run_queue([self.entry("SK", channel="general")], env,
                                  (RuntimeError, "DISCORD_WEBHOOK_URL_GENERAL_SK"))
        self.assertEqual(calls, [])

    def test_invalid_route_stops_before_posting(self):
        calls, _ = self.run_queue([self.entry("HU", channel="welcome")], self.webhooks,
                                  (ValueError, "Invalid channel"))
        self.assertEqual(calls, [])

    def test_sent_and_future_items_do_not_post(self):
        items = [self.entry("HU", channel="general", status="sent"),
                 self.entry("SK", id="future", channel="fun", send_at="2099-01-01T10:00:00+01:00")]
        self.assertEqual(self.run_queue(items, self.webhooks), ([], []))
