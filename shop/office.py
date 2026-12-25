"""Stand-in for the shop's own office tools and partner API. It answers with what reached it."""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class Office(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def answer(self):
        size = int(self.headers.get("Content-Length") or 0)
        received = 0
        while received < size:
            chunk = self.rfile.read(min(65536, size - received))
            if not chunk:
                break
            received += len(chunk)
        wait = parse_qs(urlsplit(self.path).query).get("wait")
        if wait:
            time.sleep(min(float(wait[0]), 20))
        body = json.dumps({
            "pod": os.environ.get("HOSTNAME"),
            "method": self.command,
            "path": self.path,
            "body_bytes": received,
            "headers": {k.lower(): v for k, v in self.headers.items()},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_OPTIONS = answer

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("", 8080), Office).serve_forever()
