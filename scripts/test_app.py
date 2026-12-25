"""HTTP checks for the Wisecow container. Test code only; the server is Bash."""
import concurrent.futures
import re
import socket
import sys
import time

PORT = int(sys.argv[1])
HOST = b"Host: x\r\n"


def send(*parts, pause=0.0):
    """Send raw bytes and return (status, headers, body)."""
    with socket.create_connection(("127.0.0.1", PORT), timeout=20) as s:
        for i, part in enumerate(parts):
            if i:
                time.sleep(pause)
            s.sendall(part)
        data = b""
        while chunk := s.recv(65536):
            data += chunk
    if not data:
        return 0, {}, b""
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n")
    headers = dict(line.lower().split(": ", 1) for line in lines[1:])
    return int(lines[0].split()[1]), headers, body


def get(path=b"/", method=b"GET"):
    return send(method + b" " + path + b" HTTP/1.1\r\n" + HOST + b"\r\n")


def check(name, ok, detail=""):
    print(("PASS: " if ok else "FAIL: ") + name, "" if ok else detail)
    if not ok:
        sys.exit(1)


if "--slow" in sys.argv:
    result = send(b"GET / HTTP/1.1\r\n", HOST + b"\r\n", pause=2.5)
    check("a request in progress finishes during shutdown", result[0] == 200, result)
    sys.exit()

for _ in range(50):
    try:
        if get(b"/health")[0] == 200:
            break
    except OSError:
        pass
    time.sleep(0.2)

status, headers, body = get()
check("/ returns a cow", status == 200 and b"(oo)" in body, (status, body))
check("Content-Length is exact", int(headers["content-length"]) == len(body), headers)
check("page is HTML", headers["content-type"] == "text/html; charset=utf-8", headers)
status, headers, body = get(method=b"HEAD")
check("HEAD has no body", status == 200 and body == b"" and int(headers["content-length"]) > 0)
check("/health returns ok", get(b"/health")[2] == b"ok\n")
check("query text is ignored", get(b"/?a=1")[0] == 200)

pages = [get()[2] for _ in range(40)]
inside = [p.split(b"<pre>")[1].split(b"</pre>")[0] for p in pages]
check("quotes are HTML-escaped",
      not any(re.search(rb"[<>]|&(?!amp;|lt;|gt;)", t) for t in inside))

bad = [
    ("garbage", 400, b"hello\r\n\r\n"),
    ("path without a slash", 400, b"GET x HTTP/1.1\r\n" + HOST + b"\r\n"),
    ("unsafe path characters", 400, b"GET /<x> HTTP/1.1\r\n" + HOST + b"\r\n"),
    ("missing Host", 400, b"GET / HTTP/1.1\r\n\r\n"),
    ("two Hosts", 400, b"GET / HTTP/1.1\r\n" + HOST * 2 + b"\r\n"),
    ("bad header", 400, b"GET / HTTP/1.1\r\n" + HOST + b"nope\r\n\r\n"),
    ("unknown page", 404, b"GET /nope HTTP/1.1\r\n" + HOST + b"\r\n"),
    ("DELETE", 405, b"DELETE / HTTP/1.1\r\n" + HOST + b"\r\n"),
    ("request body", 413, b"POST / HTTP/1.1\r\n" + HOST + b"Content-Length: 5\r\n\r\nhello"),
    ("chunked body", 413, b"POST / HTTP/1.1\r\n" + HOST + b"Transfer-Encoding: chunked\r\n\r\n"),
    ("long URL", 414, b"GET /" + b"a" * 5000 + b" HTTP/1.1\r\n" + HOST + b"\r\n"),
    ("large header", 431, b"GET / HTTP/1.1\r\n" + HOST + b"X: " + b"a" * 20000 + b"\r\n\r\n"),
    ("many headers", 431, b"GET / HTTP/1.1\r\n" + HOST + b"X: a\r\n" * 60 + b"\r\n"),
    ("HTTP/2.0", 505, b"GET / HTTP/2.0\r\n" + HOST + b"\r\n"),
]
for name, want, raw in bad:
    got = send(raw)[0]
    check(f"{name} returns {want}", got == want, got)
check("HTTP/1.0 works without Host", send(b"GET / HTTP/1.0\r\n\r\n")[0] == 200)

with concurrent.futures.ThreadPoolExecutor(20) as pool:
    results = list(pool.map(lambda _: get()[0], range(100)))
check("100 requests, 20 at a time, all succeed", results == [200] * 100, results)

with socket.create_connection(("127.0.0.1", PORT), timeout=20) as slow:
    slow.sendall(b"GET / HTTP/1.1\r\n")
    start = time.time()
    check("a slow client does not block others", get(b"/health")[0] == 200 and time.time() - start < 2)
    answer = slow.recv(1024)
    waited = time.time() - start
    check("a slow client gets 408 after about 5 seconds", b" 408 " in answer and 3 < waited < 7, (waited, answer))
