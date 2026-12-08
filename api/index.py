"""Vercel entry point for the live demo API. All logic is in the vtf/web package."""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vtf.web import MAX_BODY, handle  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def _run(self, method):
        try:
            length = int(self.headers.get("content-length") or 0)
        except ValueError:
            length = 0
        body = self.rfile.read(min(length, MAX_BODY + 1)) if length > 0 else b""
        headers = {k.lower(): v for k, v in self.headers.items()}
        who = (headers.get("x-real-ip") or headers.get("x-forwarded-for", "").split(",")[0].strip()
               or self.client_address[0])
        status, payload = handle(method, self.path, body, headers, who)
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._run("GET")

    def do_POST(self):
        self._run("POST")

    def log_message(self, *args):      # no request logging: requests, keys and addresses are never written to the logs
        pass
