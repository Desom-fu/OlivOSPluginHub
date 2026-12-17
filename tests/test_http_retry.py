import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import http_util  # noqa: E402


class RetryTests(unittest.TestCase):
    def test_transient_error_retries_with_backoff(self):
        calls = []

        def action():
            calls.append(1)
            if len(calls) < 3:
                raise http_util.HttpError("HTTP 503 Service Unavailable: api.github.com")
            return "ok"

        original_sleep = http_util.time.sleep
        sleeps = []
        http_util.time.sleep = sleeps.append
        try:
            result = http_util.retry_transient(action, attempts=3, base_delay=2.0)
        finally:
            http_util.time.sleep = original_sleep
        self.assertEqual(result, "ok")
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [2.0, 4.0])

    def test_permanent_error_not_retried(self):
        calls = []

        def action():
            calls.append(1)
            raise http_util.HttpError("HTTP 404 Not Found: api.github.com")

        with self.assertRaises(http_util.HttpError):
            http_util.retry_transient(action, attempts=3)
        self.assertEqual(len(calls), 1)

    def test_retry_exhaustion(self):
        calls = []

        def action():
            calls.append(1)
            raise http_util.HttpError("请求失败 api.github.com: timed out")

        original_sleep = http_util.time.sleep
        http_util.time.sleep = lambda _: None
        try:
            with self.assertRaises(http_util.HttpError):
                http_util.retry_transient(action, attempts=3)
        finally:
            http_util.time.sleep = original_sleep
        self.assertEqual(len(calls), 3)


if __name__ == "__main__":
    unittest.main()
