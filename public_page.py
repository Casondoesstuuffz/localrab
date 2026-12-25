#!/usr/bin/env python3
"""A tiny read-only web page for the newest LocalRAB run: <output>/latest/ (index.html, maps, loops).

On/off, port and bind address are [public_page] in localrab.toml. Only files inside the newest run folder,
the method page and verify/ are served; nothing can be written. There is no login: bind 127.0.0.1 (default)
to keep it on this machine, or "0.0.0.0" for your network. Put a real web server in front of it before
exposing it to the internet.

    .venv/bin/python public_page.py            (Ctrl-C to stop; tools/schedule.py writes a systemd unit)
"""
import http.server
import os
import posixpath
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import localrab_config as C  # noqa: E402

ROOTS = {"": lambda: os.path.realpath(os.path.join(C.OUT, "latest")),
         "verify": lambda: os.path.realpath(os.path.join(C.OUT, "verify")),
         "docs": lambda: os.path.join(HERE, "docs")}
TYPES = {".html": "text/html; charset=utf-8", ".png": "image/png", ".gif": "image/gif", ".json": "application/json",
         ".txt": "text/plain; charset=utf-8", ".csv": "text/csv", ".svg": "image/svg+xml", ".css": "text/css"}


class H(http.server.BaseHTTPRequestHandler):
    server_version = "localrab"
    sys_version = ""

    def do_GET(self):
        p = posixpath.normpath(urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)).lstrip("/")
        head, _, rest = p.partition("/")
        if head in ROOTS and head:
            root, rel = ROOTS[head](), rest
        else:
            root, rel = ROOTS[""](), p if p != "." else ""
        f = os.path.realpath(os.path.join(root, rel or "index.html"))
        if os.path.isdir(f):
            f = os.path.join(f, "index.html")
        ext = os.path.splitext(f)[1].lower()
        if not f.startswith(root + os.sep) or ext not in TYPES or not os.path.isfile(f):
            self.send_error(404)
            return
        data = open(f, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", TYPES[ext])
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=60")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *a):
        pass


if __name__ == "__main__":
    if not C.PUBLIC.get("enabled"):
        raise SystemExit("public_page: off in localrab.toml ([public_page] enabled = false)")
    addr = (C.PUBLIC.get("bind", "127.0.0.1"), int(C.PUBLIC.get("port", 8800)))
    print(f"public_page: http://{addr[0]}:{addr[1]}/  (serving {C.OUT}/latest)", flush=True)
    http.server.ThreadingHTTPServer(addr, H).serve_forever()
