"""Run the live demo on this machine:  python dev_server.py  then open http://localhost:8000

Serves public/ and report/ and routes /api/index to the same handler Vercel uses.
The response headers (including the Content-Security-Policy) are read from
vercel.json, so a policy violation shows up locally. The server holds no API
key and reads no .env file: paste your own key in the page. The optional rate
limits REQUESTS_PER_HOUR and ASKS_PER_HOUR are read from the environment.
"""
import json
import mimetypes
import re
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

from api.index import handler

ROOT = Path(__file__).parent
HEADER_RULES = [(re.compile(rule["source"]), rule["headers"])
                for rule in json.loads((ROOT / "vercel.json").read_text())["headers"]]


def headers_for(path: str) -> dict:
    out = {}
    for pattern, headers in HEADER_RULES:
        if pattern.fullmatch(path):
            out.update({h["key"]: h["value"] for h in headers if h["key"] != "Strict-Transport-Security"})
    return out


class Dev(handler):
    allowed_hosts: tuple = ()

    def _local_only(self) -> bool:
        # A hostile web page can point its own domain at 127.0.0.1 (DNS rebinding). Its requests
        # would carry that domain in Host, so anything but localhost is refused.
        if self.headers.get("host") in self.allowed_hosts:
            return True
        self.send_error(403, "This development server only answers to localhost.")
        return False

    def do_POST(self):
        if self._local_only():
            super().do_POST()

    def do_GET(self):
        if not self._local_only():
            return
        path = self.path.split("?")[0]
        if path.startswith("/api/"):
            return super().do_GET()
        base, rel = (ROOT / "report", path[8:]) if path.startswith("/report/") else (ROOT / "public", path[1:])
        f = (base / (rel or "index.html")).resolve()
        if not f.is_file() or base.resolve() not in f.parents:
            self.send_error(404)
            return
        data = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for key, value in headers_for(path).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    Dev.allowed_hosts = (f"localhost:{port}", f"127.0.0.1:{port}")
    print(f"Breakpoint live demo on http://localhost:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Dev).serve_forever()
