"""Offline tests for the authorized calendar sender."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

SCRIPT = Path(__file__).resolve().parents[1] / "f/pipelines/personal_assistant_calendar/run.py"
with patch.dict(sys.modules, {"wmill": SimpleNamespace(get_variable=lambda _: None)}):
    spec = importlib.util.spec_from_file_location("calendar_job", SCRIPT)
    job = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(job)
APPROVED_PIN = job.ENDPOINT_PIN


class CalendarSenderTests(unittest.TestCase):
    endpoint = "https://dashboard.example/api/calendar/snapshots"

    def setUp(self):
        pin = hashlib.sha256(self.endpoint.encode()).hexdigest()
        self.pin = patch.object(job, "ENDPOINT_PIN", pin)
        self.pin.start()
        self.addCleanup(self.pin.stop)

    def test_configured_docker_endpoint_matches_pin(self):
        approved = "http://personal-assistant:8765/api/calendar/snapshots"
        self.assertEqual(APPROVED_PIN, hashlib.sha256(approved.encode()).hexdigest())

    def test_authenticated_post_without_redirects(self):
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = io.BytesIO(b'{"status":"stored"}')
        with patch.object(job, "build_opener", return_value=opener) as build:
            result = job.submit_snapshot({"version": 1}, self.endpoint, "test-token")
        self.assertEqual(result, "stored")
        self.assertIsInstance(build.call_args.args[0], job.NoRedirect)
        self.assertIsNone(job.NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.example"))
        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
        self.assertEqual(json.loads(request.data), {"version": 1})

    def test_unapproved_endpoint_and_invalid_secret_never_connect(self):
        with patch.object(job, "build_opener") as build:
            for endpoint, token in [("https://other.example/api/calendar/snapshots", "test"),
                                    (self.endpoint + "?x=1", "test"),
                                    (self.endpoint, "bad\nsecret")]:
                with self.subTest(), self.assertRaises(RuntimeError):
                    job.submit_snapshot({}, endpoint, token)
            build.assert_not_called()

    def test_error_does_not_expose_credentials_or_response(self):
        opener = MagicMock()
        opener.open.side_effect = HTTPError(self.endpoint, 401, "private", {}, None)
        with patch.object(job, "build_opener", return_value=opener):
            with self.assertRaisesRegex(RuntimeError, "HTTP 401") as error:
                job.submit_snapshot({}, self.endpoint, "test-token")
        self.assertNotIn(self.endpoint, str(error.exception))
        self.assertNotIn("test-token", str(error.exception))

    def test_incomplete_fetch_never_submits(self):
        with patch.object(job.wmill, "get_variable", return_value="test"), \
             patch.object(job, "fetch_day", side_effect=RuntimeError("unavailable")), \
             patch.object(job, "submit_snapshot") as submit:
            with self.assertRaises(RuntimeError):
                job.main()
            submit.assert_not_called()

    def test_main_submits_complete_snapshot(self):
        variables = {"f/infrastructure/outlook_ics_url": "test-outlook",
                     "f/infrastructure/personal_assistant_calendar_endpoint": self.endpoint,
                     "f/infrastructure/personal_assistant_calendar_token": "test-token"}
        with patch.object(job.wmill, "get_variable", side_effect=variables.get), \
             patch.object(job, "fetch_day", side_effect=lambda day, _: {"date": day.isoformat(), "events": []}), \
             patch.object(job, "submit_snapshot", return_value="stored") as submit:
            result = job.main()
        snapshot, endpoint, token = submit.call_args.args
        self.assertEqual(len(snapshot["days"]), 7)
        self.assertEqual(snapshot["timezone"], "America/New_York")
        self.assertEqual((endpoint, token), (self.endpoint, "test-token"))
        self.assertEqual(result["status"], "stored")
        self.assertEqual(set(result), {"status", "days", "generated_at"})


if __name__ == "__main__":
    unittest.main()

