"""Tests for log_analyzer."""

import contextlib
import io
import os
import tempfile
import unittest

import log_analyzer


def line(ip="203.0.113.5", request="GET /home HTTP/1.1", status=200, size="512",
         extra=' "-" "Mozilla/5.0"', user="-"):
    return (f'{ip} - {user} [24/Dec/2026:10:00:00 +0530] '
            f'"{request}" {status} {size}{extra}\n')


class ParseTests(unittest.TestCase):
    def test_combined_and_common_formats(self):
        expected = ("203.0.113.5", "/home", 200)
        self.assertEqual(log_analyzer.parse_line(line()), expected)
        self.assertEqual(log_analyzer.parse_line(line(extra="")), expected)

    def test_text_after_question_mark_is_dropped(self):
        entry = log_analyzer.parse_line(line(request="GET /search?q=a HTTP/1.1"))
        self.assertEqual(entry[1], "/search")

    def test_unusual_but_valid_lines(self):
        cases = {
            "ipv6": (line(ip="2001:db8::1"), ("2001:db8::1", "/home", 200)),
            "no size": (line(status=304, size="-"), ("203.0.113.5", "/home", 304)),
            "user name": (line(user="asha k"), ("203.0.113.5", "/home", 200)),
            "quote in page": (line(request=r'GET /a\"b HTTP/1.1'),
                              ("203.0.113.5", r'/a\"b', 200)),
            "broken request": (line(request=r"\x16\x03\x01", status=400),
                               ("203.0.113.5", None, 400)),
            "empty request": (line(request="-", status=408),
                              ("203.0.113.5", None, 408)),
        }
        for name, (text, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(log_analyzer.parse_line(text), expected)

    def test_404_elsewhere_in_line_is_not_a_404(self):
        entry = log_analyzer.parse_line(line(request="GET /404 HTTP/1.1", size="404"))
        self.assertEqual(entry[2], 200)

    def test_unreadable_line(self):
        self.assertIsNone(log_analyzer.parse_line("this is not a log line\n"))


class AnalyzeTests(unittest.TestCase):
    def test_counts(self):
        stats = log_analyzer.analyze([
            line(), line(), line(ip="198.51.100.7"),
            line(request="GET /old HTTP/1.1", status=404),
            line(request="-", status=400),
            "garbage\n", "\n",
        ])
        self.assertEqual(stats.total, 5)
        self.assertEqual(stats.skipped, 1)  # blank lines are not counted
        self.assertEqual(stats.statuses, {200: 3, 404: 1, 400: 1})
        self.assertEqual(stats.pages, {"/home": 3, "/old": 1})
        self.assertEqual(stats.missing_pages, {"/old": 1})
        self.assertEqual(stats.ips, {"203.0.113.5": 4, "198.51.100.7": 1})

    def test_top_list_order_and_limit(self):
        rows = log_analyzer.top_section("T", {"/b": 2, "/a": 2, "/c": 9, "/d": 1}, 3)
        self.assertEqual([row.split()[1] for row in rows[2:]], ["/c", "/a", "/b"])


class MainTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.log = self.write("access.log",
                              line() + line(request="GET /x HTTP/1.1", status=404))

    def write(self, name, text):
        path = os.path.join(self.folder, name)
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
        return path

    def run_main(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                code = log_analyzer.main(list(args))
            except SystemExit as exc:
                code = exc.code
        return code, output.getvalue()

    def test_report_is_printed_and_saved(self):
        saved = os.path.join(self.folder, "report.txt")
        code, output = self.run_main(self.log, "--output", saved)
        self.assertEqual(code, 0)
        self.assertIn("404 errors:       1 (50.0% of requests)", output)
        with open(saved, encoding="utf-8") as file:
            self.assertEqual(file.read(), output)

    def test_no_readable_lines_gives_exit_code_1(self):
        for text in ("", "garbage\n"):
            with self.subTest(text):
                self.assertEqual(self.run_main(self.write("bad.log", text))[0], 1)

    def test_wrong_input_gives_exit_code_2(self):
        for args in (["/no/such/file"], [self.folder], [self.log, "--top", "0"],
                     [self.log, "--output", "/no/such/folder/r.txt"]):
            with self.subTest(args):
                self.assertEqual(self.run_main(*args)[0], 2)

    def test_output_never_overwrites_the_log(self):
        with open(self.log, encoding="utf-8") as file:
            before = file.read()
        self.assertEqual(self.run_main(self.log, "--output", self.log)[0], 2)
        with open(self.log, encoding="utf-8") as file:
            self.assertEqual(file.read(), before)

    def test_bytes_that_are_not_text_do_not_crash(self):
        with open(self.log, "ab") as file:
            file.write(line(request="GET /@ HTTP/1.1").encode().replace(b"@", b"\xff"))
        code, output = self.run_main(self.log)
        self.assertEqual(code, 0)
        self.assertIn(r"/\xff", output)


if __name__ == "__main__":
    unittest.main()
