"""Tests for app_health_checker. They use a small local server, not the internet."""

import contextlib
import io
import os
import socket
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import app_health_checker as checker

HEALTHY = set(range(200, 300))


class Handler(BaseHTTPRequestHandler):
    flaky_hits = 0

    def do_GET(self):
        location = None
        if self.path == "/redirect":
            code, location = 302, "/status/200"
        elif self.path == "/loop":
            code, location = 302, "/loop"
        elif self.path == "/slow":
            time.sleep(1)
            code = 200
        elif self.path == "/flaky":  # fails the first time, then works
            Handler.flaky_hits += 1
            code = 503 if Handler.flaky_hits == 1 else 200
        else:  # /status/<code>
            code = int(self.path.rsplit("/", 1)[1])
        with contextlib.suppress(ConnectionError):
            self.send_response(code)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, *args):
        pass


class HealthCheckerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.flaky_hits = 0

    def check(self, path, timeout=5):
        result = checker.check_once(self.base + path, timeout)
        return result, checker.is_up(result, HEALTHY)

    def run_main(self, *args):
        """Run the script and return its exit code and everything it printed."""
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                code = checker.main(list(args))
            except SystemExit as exc:
                code = exc.code
        return code, output.getvalue()

    def test_status_codes(self):
        for code, expected_up in [(200, True), (204, True), (404, False),
                                  (500, False), (503, False)]:
            with self.subTest(code=code):
                result, up = self.check(f"/status/{code}")
                self.assertEqual(result.code, code)
                self.assertEqual(up, expected_up)

    def test_redirect_to_working_page_is_up(self):
        result, up = self.check("/redirect")
        self.assertEqual(result.code, 200)
        self.assertTrue(up)

    def test_redirect_loop_is_down(self):
        result, up = self.check("/loop")
        self.assertEqual(result.code, 302)
        self.assertFalse(up)

    def test_timeout_is_down(self):
        result, up = self.check("/slow", timeout=0.2)
        self.assertIsNone(result.code)
        self.assertIn("no reply within 0.2s", result.error)
        self.assertFalse(up)

    def test_connection_refused_is_down(self):
        with socket.socket() as sock:  # find a port that nothing is using
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        result = checker.check_once(f"http://127.0.0.1:{port}", 5)
        self.assertIsNone(result.code)
        self.assertIn("refused", result.error)
        self.assertFalse(checker.is_up(result, HEALTHY))

    def test_retry_recovers_from_short_glitch(self):
        url = self.base + "/flaky"
        result = checker.check_with_retries(url, 5, 2, HEALTHY, delay=0)
        self.assertEqual(result.code, 200)
        self.assertEqual(Handler.flaky_hits, 2)

    def test_without_retry_glitch_is_down(self):
        result = checker.check_with_retries(self.base + "/flaky", 5, 0, HEALTHY)
        self.assertEqual(result.code, 503)

    def test_expect_option(self):
        url = self.base + "/status/401"
        self.assertEqual(self.run_main(url, "--retries", "0")[0], 1)
        self.assertEqual(self.run_main(url, "--expect", "401")[0], 0)

    def test_exit_code_and_output(self):
        code, output = self.run_main(self.base + "/status/200")
        self.assertEqual(code, 0)
        self.assertIn("| UP ", output)
        self.assertIn("HTTP 200 OK", output)
        self.assertNotIn("Summary", output)

        code, output = self.run_main(self.base + "/status/500", "--retries", "0")
        self.assertEqual(code, 1)
        self.assertIn("| DOWN |", output)

    def test_uptime_summary_and_log_file(self):
        with tempfile.TemporaryDirectory() as folder:
            log = os.path.join(folder, "health.log")
            code, output = self.run_main(
                self.base + "/flaky", "--count", "4", "--interval", "0",
                "--retries", "0", "--log-file", log)
            with open(log, encoding="utf-8") as saved:
                self.assertEqual(saved.read(), output)
        self.assertEqual(code, 0)
        self.assertIn("4 checks, 3 UP, 1 DOWN, uptime 75.00%", output)

    def test_ctrl_c_still_prints_summary(self):
        with mock.patch.object(checker.time, "sleep", side_effect=KeyboardInterrupt):
            code, output = self.run_main(self.base + "/status/200", "--count", "5")
        self.assertEqual(code, 0)
        self.assertIn("1 checks, 1 UP, 0 DOWN, uptime 100.00%", output)

    def test_wrong_input_gives_exit_code_2(self):
        good = self.base + "/status/200"
        cases = [
            ["localhost:8000"], ["ftp://example.com"], ["http://"],
            ["http://localhost:abc"],
            [good, "--expect", "abc"], [good, "--expect", "299-200"],
            [good, "--timeout", "0"], [good, "--timeout", "nan"],
            [good, "--count", "0"], [good, "--retries", "-1"],
            [good, "--log-file", "/no/such/folder/health.log"],
        ]
        for args in cases:
            with self.subTest(args=args):
                self.assertEqual(self.run_main(*args)[0], 2)


if __name__ == "__main__":
    unittest.main()
