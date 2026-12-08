"""Tests for the two entry points: the Vercel function (api/index.py) and the local server (dev_server.py).

Both are run as real HTTP servers on the loopback interface.
"""
import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

import dev_server
from api import index
from vtf.web import MAX_BODY


def serve(test, handler_class):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_class)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return server.server_address[1]


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body=body, headers=headers or {})
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response, data


class VercelEntry(unittest.TestCase):
    def setUp(self):
        self.seen = []
        patcher = mock.patch.object(index, "handle", side_effect=self.record)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.port = serve(self, index.handler)

    def record(self, method, path, body, headers, who):
        self.seen.append(dict(method=method, path=path, body=body, headers=headers, who=who))
        return 418, {"ok": True}

    def test_reply_is_json_with_the_status_and_no_caching(self):
        response, data = request(self.port, "POST", "/api/index?r=item", b'{"a": 1}', {"Content-Type": "application/json"})
        self.assertEqual((response.status, json.loads(data)), (418, {"ok": True}))
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
        self.assertTrue(response.getheader("Content-Type").startswith("application/json"))
        call = self.seen[0]
        self.assertEqual((call["method"], call["path"], call["body"]), ("POST", "/api/index?r=item", b'{"a": 1}'))
        self.assertEqual(call["headers"]["content-type"], "application/json")       # keys arrive lower-case

    def test_the_visitor_is_the_address_the_platform_reports(self):
        cases = [({"X-Real-IP": "203.0.113.7", "X-Forwarded-For": "198.51.100.1"}, "203.0.113.7"),
                 ({"X-Forwarded-For": "198.51.100.1, 10.0.0.1"}, "198.51.100.1"),
                 ({}, "127.0.0.1")]
        for headers, expected in cases:
            request(self.port, "GET", "/api/index?r=meta", headers=headers)
            self.assertEqual(self.seen[-1]["who"], expected, headers)

    def test_an_oversized_body_is_read_only_up_to_the_cap(self):
        request(self.port, "POST", "/api/index?r=item", b"x" * (MAX_BODY + 5000))
        self.assertEqual(len(self.seen[0]["body"]), MAX_BODY + 1)      # one byte over, so the app can refuse it

    def test_a_bad_content_length_is_treated_as_no_body(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest("POST", "/api/index?r=item")
        conn.putheader("Content-Length", "lots")
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 418)
        conn.close()
        self.assertEqual(self.seen[0]["body"], b"")


class LocalServer(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), dev_server.Dev)
        self.port = server.server_address[1]
        patcher = mock.patch.object(dev_server.Dev, "allowed_hosts", (f"localhost:{self.port}", f"127.0.0.1:{self.port}"))
        patcher.start()
        self.addCleanup(patcher.stop)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def test_pages_carry_the_production_security_headers(self):
        response, data = request(self.port, "GET", "/")
        self.assertEqual(response.status, 200)
        self.assertIn(b"Breakpoint", data)
        self.assertIn("script-src 'self'", response.getheader("Content-Security-Policy"))
        self.assertEqual(response.getheader("X-Frame-Options"), "DENY")
        self.assertIsNone(response.getheader("Strict-Transport-Security"))     # plain HTTP locally

    def test_another_host_name_is_refused(self):
        for method in ("GET", "POST"):
            response, _ = request(self.port, method, "/api/index?r=meta", headers={"Host": "evil.example"})
            self.assertEqual(response.status, 403, method)

    def test_files_outside_the_site_are_not_served(self):
        for path in ("/../.env", "/..%2f.env", "/report/../../.env", "/.env", "/nope.html"):
            response, _ = request(self.port, "GET", path)
            self.assertEqual(response.status, 404, path)

    def test_the_api_is_routed_to_the_same_handler(self):
        response, data = request(self.port, "GET", "/api/index?r=meta")
        self.assertEqual(response.status, 200)
        self.assertIn("families", json.loads(data))


if __name__ == "__main__":
    unittest.main()
