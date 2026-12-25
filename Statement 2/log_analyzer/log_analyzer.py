#!/usr/bin/env python3
"""Read an Apache or Nginx access log and print a short summary report.

Exit codes: 0 = report made, 1 = no readable log lines, 2 = wrong input.
"""

import argparse
import os
import re
import sys
from collections import Counter

# Works for the "common" and "combined" formats, the usual Apache/Nginx ones:
# 203.0.113.5 - - [24/Dec/2026:10:00:00 +0530] "GET /home HTTP/1.1" 200 512 ...
LINE = re.compile(
    r'^(?P<ip>\S+) \S+ .*?\[[^\]]+\] '
    r'"(?P<request>(?:[^"\\]|\\.)*)" (?P<status>\d{3}) (?:\d+|-)(?:\s|$)'
)
REQUEST = re.compile(r"^[A-Z]+ (?P<target>.+?)(?: HTTP/[\d.]+)?$")


def parse_line(line):
    """Return (ip, page, status), or None if the line is not in a known format.

    page is None when the visitor sent a broken request with no page in it.
    """
    match = LINE.match(line)
    if not match:
        return None
    request = REQUEST.match(match["request"])
    # Drop the part after "?" so /search?q=a and /search?q=b are one page.
    page = request["target"].split("?", 1)[0] if request else None
    return match["ip"], page, int(match["status"])


class Stats:
    def __init__(self):
        self.total = 0
        self.skipped = 0
        self.statuses = Counter()
        self.pages = Counter()
        self.missing_pages = Counter()
        self.ips = Counter()


def analyze(lines):
    stats = Stats()
    for line in lines:
        if not line.strip():
            continue
        entry = parse_line(line)
        if entry is None:
            stats.skipped += 1
            continue
        ip, page, status = entry
        stats.total += 1
        stats.statuses[status] += 1
        stats.ips[ip] += 1
        if page is not None:
            stats.pages[page] += 1
            if status == 404:
                stats.missing_pages[page] += 1
    return stats


def top_section(title, counter, top):
    # Highest count first; equal counts are sorted by name.
    rows = sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:top]
    body = [f"  {count:>7}  {name}" for name, count in rows] or ["  (none)"]
    return ["", title, *body]


def format_report(name, stats, top):
    lines = [
        f"Log report: {name}",
        "",
        f"Total requests:   {stats.total}",
        f"Different IPs:    {len(stats.ips)}",
        f"404 errors:       {stats.statuses[404]} "
        f"({stats.statuses[404] / stats.total * 100:.1f}% of requests)",
        f"Skipped lines:    {stats.skipped}",
        "",
        "Requests by status code",
    ]
    lines += [f"  {n:>7}  {code}" for code, n in sorted(stats.statuses.items())]
    lines += top_section(f"Most requested pages (top {top})", stats.pages, top)
    lines += top_section(f"IPs with the most requests (top {top})", stats.ips, top)
    lines += top_section(f"Pages with the most 404s (top {top})",
                         stats.missing_pages, top)
    return "\n".join(lines)


def positive_int(text):
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError("must be a whole number, 1 or more")
    return int(text)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Summarize an Apache or Nginx access log."
    )
    parser.add_argument("log_file", help="path of the access log")
    parser.add_argument("--top", type=positive_int, default=5,
                        help="how many rows to show in each list (default: 5)")
    parser.add_argument("--output", help="also save the report to this file")
    args = parser.parse_args(argv)

    try:
        with open(args.log_file, encoding="utf-8", errors="backslashreplace") as log:
            stats = analyze(log)
    except OSError as exc:
        parser.error(f"cannot read log file: {exc}")

    if stats.total == 0:
        print(f"No readable log lines in {args.log_file} "
              f"({stats.skipped} lines skipped).", file=sys.stderr)
        return 1

    report = format_report(args.log_file, stats, args.top)
    print(report)
    if args.output:
        try:
            if os.path.exists(args.output) and os.path.samefile(
                    args.output, args.log_file):
                parser.error("--output must not be the log file itself")
            with open(args.output, "w", encoding="utf-8") as file:
                file.write(report + "\n")
        except OSError as exc:
            parser.error(f"cannot save report: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
