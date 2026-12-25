#!/usr/bin/env python3
"""Check if an application is UP or DOWN by looking at its HTTP status code.

Exit codes: 0 = last check UP, 1 = last check DOWN, 2 = wrong input.
"""

import argparse
import http.client
import math
import sys
import time
import urllib.error
import urllib.request
from collections import namedtuple
from datetime import datetime
from urllib.parse import urlsplit

RETRY_DELAY = 1  # seconds to wait before trying a failed check again

# code is None when the application did not answer.
# error is None when a normal HTTP reply was received.
Result = namedtuple("Result", "code seconds error")


def check_once(url, timeout):
    """Send one GET request. Redirects are followed to the final page."""
    request = urllib.request.Request(
        url, headers={"User-Agent": "app-health-checker/1.0"}
    )
    code = error = None
    start = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            code = response.status
    except urllib.error.HTTPError as exc:
        # The server answered, but with an error code such as 404 or 500.
        code = exc.code
        if 300 <= code < 400:
            error = "redirect did not finish"
        exc.close()
    except (OSError, http.client.HTTPException, ValueError) as exc:
        # No usable answer: timeout, refused, DNS, SSL or a broken reply.
        reason = getattr(exc, "reason", None) or exc
        if isinstance(reason, TimeoutError):
            error = f"no reply within {timeout:g}s"
        else:
            error = str(reason) or type(reason).__name__
    return Result(code, time.monotonic() - start, error)


def is_up(result, expected):
    """UP means a normal reply arrived and its code is a healthy one."""
    return result.error is None and result.code in expected


def check_with_retries(url, timeout, retries, expected, delay=RETRY_DELAY):
    """Try again after a failure, so a short glitch is not reported as DOWN."""
    result = check_once(url, timeout)
    for _ in range(retries):
        if is_up(result, expected):
            break
        time.sleep(delay)
        result = check_once(url, timeout)
    return result


def format_result(url, result, up):
    details = []
    if result.code is not None:
        phrase = http.client.responses.get(result.code, "")
        details.append(f"HTTP {result.code} {phrase}".strip())
    if result.error:
        details.append(result.error)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    status = "UP" if up else "DOWN"
    return (
        f"{now} | {status:<4} | {url} | {', '.join(details)} "
        f"| {result.seconds * 1000:.0f} ms"
    )


def format_summary(history):
    total, up = len(history), sum(history)
    return (
        f"Summary: {total} checks, {up} UP, {total - up} DOWN, "
        f"uptime {up / total * 100:.2f}%"
    )


def valid_url(text):
    try:
        parts = urlsplit(text)
        parts.port  # raises ValueError if the port is not valid
        ok = parts.scheme in ("http", "https") and parts.hostname
    except ValueError:
        ok = False
    if not ok or any(c.isspace() for c in text):
        raise argparse.ArgumentTypeError(
            f"'{text}' is not a valid http:// or https:// address"
        )
    return text


def valid_codes(text):
    """Turn '200', '200,401' or '200-299' into a set of codes."""
    codes = set()
    try:
        for part in text.split(","):
            first, dash, last = part.partition("-")
            low = int(first)
            high = int(last) if dash else low
            if not 100 <= low <= high <= 599:
                raise ValueError
            codes.update(range(low, high + 1))
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{text}' is not valid, use for example 200 or 200,401 or 200-299"
        ) from None
    return codes


def number(kind, minimum, include_minimum=True):
    """Build an argparse type that checks the lowest allowed value."""

    def convert(text):
        try:
            value = kind(text)
        except ValueError:
            value = math.nan
        ok = value >= minimum if include_minimum else value > minimum
        if not ok or math.isinf(value):
            word = "at least" if include_minimum else "more than"
            raise argparse.ArgumentTypeError(f"must be a number {word} {minimum}")
        return value

    return convert


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Check if an application is UP or DOWN using HTTP status codes."
    )
    parser.add_argument("url", type=valid_url, help="address of the application")
    parser.add_argument("--timeout", type=number(float, 0, False), default=5,
                        help="seconds to wait for a reply (default: 5)")
    parser.add_argument("--retries", type=number(int, 0), default=2,
                        help="extra tries after a failure (default: 2)")
    parser.add_argument("--expect", type=valid_codes, default="200-299",
                        help="healthy status codes (default: 200-299)")
    parser.add_argument("--count", type=number(int, 1), default=1,
                        help="number of checks to run (default: 1)")
    parser.add_argument("--interval", type=number(float, 0), default=30,
                        help="seconds between checks (default: 30)")
    parser.add_argument("--log-file", help="also add the results to this file")
    args = parser.parse_args(argv)
    if args.log_file:
        try:
            open(args.log_file, "a", encoding="utf-8").close()
        except OSError as exc:
            parser.error(f"cannot write to log file: {exc}")
    return args


def main(argv=None):
    args = parse_args(argv)

    def report(line):
        print(line, flush=True)
        if args.log_file:
            with open(args.log_file, "a", encoding="utf-8") as log:
                log.write(line + "\n")

    history = []  # True for each UP check, False for each DOWN check
    stopped = False
    try:
        for number_done in range(args.count):
            if number_done:
                time.sleep(args.interval)
            result = check_with_retries(
                args.url, args.timeout, args.retries, args.expect
            )
            up = is_up(result, args.expect)
            history.append(up)
            report(format_result(args.url, result, up))
    except KeyboardInterrupt:
        stopped = True
        print("\nStopped by user.")

    if history and (args.count > 1 or stopped):
        report(format_summary(history))
    return 0 if history and history[-1] else 1


if __name__ == "__main__":
    sys.exit(main())
