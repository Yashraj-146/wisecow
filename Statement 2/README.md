# AccuKnox QA Trainee Assessment: Problem Statement 2

Two objectives, both written in Python:

1. [Application Health Checker](#application-health-checker-objective-4) (objective 4)
2. [Log File Analyzer](#log-file-analyzer-objective-3) (objective 3)

Both need Python 3 and nothing else. They were tested with Python 3.14 on macOS.

Run all commands below from inside the `Statement 2` folder.

## Application Health Checker (objective 4)

A Python script that checks an application's HTTP status code and says if it is **UP** or **DOWN**.

### How to run

Check once:

```bash
python3 health_checker/app_health_checker.py https://example.com
```

Check 10 times, 2 seconds apart, and save the results to a file:

```bash
python3 health_checker/app_health_checker.py https://example.com --count 10 --interval 2 --log-file health.log
```

### How it decides

| What happens | Result |
|---|---|
| Final code is 200-299 (redirects are followed) | UP |
| Any other code, such as 404 or 500 | DOWN |
| Redirects that never finish | DOWN |
| No reply: timeout, connection refused, DNS or SSL error | DOWN |

A failed check is tried 2 more times, 1 second apart, before it is reported as DOWN. This avoids false alarms from a short network problem.

### Options

| Option | Default | Meaning |
|---|---|---|
| `--timeout` | 5 | Seconds to wait for a reply |
| `--retries` | 2 | Extra tries after a failure |
| `--expect` | 200-299 | Healthy codes, for example `200`, `200,401` or `200-299` |
| `--count` | 1 | Number of checks to run |
| `--interval` | 30 | Seconds between checks |
| `--log-file` | none | Also add the results to this file |

Exit codes: `0` = last check UP, `1` = last check DOWN, `2` = wrong input.

### Sample output

Here a local server was stopped halfway through 10 checks (some lines removed):

```
2026-12-24 08:11:13 | UP   | http://localhost:8000 | HTTP 200 OK | 3 ms
2026-12-24 08:11:16 | UP   | http://localhost:8000 | HTTP 200 OK | 4 ms
2026-12-24 08:11:20 | DOWN | http://localhost:8000 | [Errno 61] Connection refused | 1 ms
2026-12-24 08:11:24 | DOWN | http://localhost:8000 | [Errno 61] Connection refused | 1 ms
Summary: 10 checks, 5 UP, 5 DOWN, uptime 50.00%
```

### Good to know

- Uptime % is the share of checks that were UP while the script was running. It is not the time since the application started.
- The script checks the status code only. It does not read the page, so a page that shows an error but returns 200 counts as UP.
- Press Ctrl+C to stop early. The summary is still shown.

### Run the tests

```bash
python3 -m unittest discover -s health_checker -v
```

The tests use a small local server, so they do not need the internet.

## Log File Analyzer (objective 3)

A Python script that reads an Apache or Nginx access log and prints a short report: number of 404 errors, most requested pages, and IP addresses with the most requests.

### How to run

Try it with the sample log in this project (made-up data):

```bash
python3 log_analyzer/log_analyzer.py log_analyzer/sample_access.log
```

Show the top 10 and also save the report to a file:

```bash
python3 log_analyzer/log_analyzer.py log_analyzer/sample_access.log --top 10 --output report.txt
```

### Options

| Option | Default | Meaning |
|---|---|---|
| `--top` | 5 | How many rows to show in each list |
| `--output` | none | Also save the report to this file (replaces the file if it exists) |

Exit codes: `0` = report made, `1` = no readable log lines, `2` = wrong input.

### Sample output

```
Log report: log_analyzer/sample_access.log

Total requests:   201
Different IPs:    8
404 errors:       28 (13.9% of requests)
Skipped lines:    1

Requests by status code
      139  200
       12  302
       19  304
        1  400
       28  404
        2  500

Most requested pages (top 5)
       48  /
       47  /products
       27  /search
       19  /style.css
       17  /about

IPs with the most requests (top 5)
       59  203.0.113.5
       36  198.51.100.7
       34  192.0.2.44
       24  198.51.100.23
       20  203.0.113.90

Pages with the most 404s (top 5)
       15  /old-page
        7  /wp-login.php
        6  /favicon.ico
```

### Good to know

- It reads the "common" and "combined" log formats, the usual ones for Apache and Nginx. Lines in any other format are skipped and counted under "Skipped lines".
- The part of an address after `?` is ignored, so `/search?q=shoes` and `/search?q=bags` count as one page.
- "Most requested pages" counts every request, including images, style files and failed requests.
- Compressed logs (`.gz`) must be unpacked first.

### Run the tests

```bash
python3 -m unittest discover -s log_analyzer -v
```
