"""Tests for the live demo's web API (vtf/web). No network is used: the transport is a fake."""
import json
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from vtf.adaptive import level_passed
from vtf.providers import PROVIDERS, Call, ReplyFormatError
from vtf.web.app import App
from vtf.web.config import Settings
from vtf.web.errors import ApiError
from vtf.web.limits import RateLimiter, visitor_key
from vtf.web.transport import HttpsTransport, check_endpoint, is_public, resolve_public, scrub

SECRET = "sk-visitor-secret-0123456789"
OPERATOR_KEY = "operator-key-abcdefgh"
ITEM = dict(family="bar_chart", level=2, seed=7, index=0)
HEADERS = {"host": "demo.example", "content-type": "application/json", "origin": "https://demo.example"}


class FakeTransport:
    """Records calls and answers like a provider would."""

    def __init__(self, reply=None, error=None):
        self.calls, self.reply, self.error = [], reply, error

    def post_json(self, call, *, secret, allow_retry=True, deadline_seconds=None):
        self.calls.append((call, secret, allow_retry))
        self.deadlines = getattr(self, "deadlines", []) + [deadline_seconds]
        if self.error:
            raise self.error
        return self.reply


def gemini_reply(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def openai_reply(content):
    return {"choices": [{"message": {"content": content}}]}


def make_app(transport=None, **settings):
    clock = [1000.0]
    app = App(Settings(hosted_key=OPERATOR_KEY, **settings), transport or FakeTransport(gemini_reply("ANSWER: A")),
              RateLimiter(clock=lambda: clock[0]))
    return app, clock


def post(app, route, data, headers=HEADERS, address="203.0.113.5"):
    return app.handle("POST", "/api/index?r=" + route, json.dumps(data).encode(), headers, address)


def hosted(model="gemini-3.8-flash"):
    return dict(ITEM, model=dict(provider="hosted", id=model))


def own(provider="openai", model="some-model", **extra):
    return dict(ITEM, model=dict(provider=provider, id=model, **extra), key=SECRET)


class Routing(unittest.TestCase):
    def test_meta_lists_tasks_providers_and_the_shared_rule(self):
        app, _ = make_app()
        status, meta = app.handle("GET", "/api/index?r=meta", b"", {}, "203.0.113.5")
        self.assertEqual(status, 200)
        self.assertEqual(len(meta["families"]), 7)
        for fam in meta["families"]:                      # every level of every task is described
            self.assertEqual(len(fam["levels"]), fam["max_level"])
            self.assertTrue(all(isinstance(note, str) and note.endswith(".") for note in fam["levels"]))
        names = [p["name"] for p in meta["providers"]]
        self.assertEqual(names, ["hosted", *PROVIDERS])
        self.assertEqual(meta["rule"], dict(threshold=0.6, margin_over_chance=0.25, stop_after_failed_levels=2))
        self.assertNotIn(OPERATOR_KEY, json.dumps(meta))

    def test_hosted_option_is_hidden_without_an_operator_key(self):
        app = App(Settings(), FakeTransport(), RateLimiter())
        names = [p["name"] for p in app.meta()["providers"]]
        self.assertNotIn("hosted", names)
        self.assertEqual(post(app, "ask", hosted())[0], 503)

    def test_unknown_route_and_method(self):
        app, _ = make_app()
        self.assertEqual(post(app, "nope", {})[0], 404)
        self.assertEqual(app.handle("GET", "/api/index?r=item", b"", {}, "203.0.113.5")[0], 404)

    def test_foreign_origin_wrong_content_type_and_big_body_are_refused(self):
        app, _ = make_app()
        self.assertEqual(post(app, "item", ITEM, {**HEADERS, "origin": "https://evil.example"})[0], 403)
        self.assertEqual(post(app, "item", ITEM, {**HEADERS, "origin": "null"})[0], 403)
        no_origin = {k: v for k, v in HEADERS.items() if k != "origin"}          # a script, not a browser
        self.assertEqual(post(app, "item", ITEM, no_origin)[0], 200)
        proxied = {**HEADERS, "host": "internal-name", "x-forwarded-host": "demo.example"}
        self.assertEqual(post(app, "item", ITEM, proxied)[0], 200)
        self.assertEqual(post(app, "item", ITEM, {**HEADERS, "content-type": "text/plain"})[0], 415)
        self.assertEqual(app.handle("POST", "/api/index?r=item", b"x" * 20_000, HEADERS, "203.0.113.5")[0], 413)
        self.assertEqual(app.handle("POST", "/api/index?r=item", b"[1]", HEADERS, "203.0.113.5")[0], 400)
        self.assertEqual(app.handle("POST", "/api/index?r=item", b"{not json", HEADERS, "203.0.113.5")[0], 400)

    def test_malformed_fields_get_400_not_500(self):
        app, _ = make_app()
        for bad in (dict(ITEM, family=[]), dict(ITEM, family="nope"), dict(ITEM, level=99), dict(ITEM, level=True),
                    dict(ITEM, seed=-1), dict(ITEM, index="0"), dict(ITEM, level=2.5)):
            self.assertEqual(post(app, "item", bad)[0], 400, bad)
        for bad in (dict(ITEM), dict(ITEM, model="x"), dict(ITEM, model=dict(provider=[], id="m")),
                    dict(ITEM, model=dict(provider="openai", id="bad id")), dict(ITEM, model=dict(provider="openai", id="m")),
                    dict(ITEM, model=dict(provider="openai", id="m"), key="short"),
                    dict(ITEM, model=dict(provider="openai", id="m"), key="has space in it"),
                    dict(ITEM, model=dict(provider="gemini", id="a/b"), key=SECRET),
                    dict(ITEM, model=dict(provider="custom", id="m"), key=SECRET),
                    dict(own(), mode="peek")):
            self.assertEqual(post(app, "ask", bad)[0], 400, bad)


class Items(unittest.TestCase):
    def test_item_is_verified_deterministic_and_hides_the_scene(self):
        app, _ = make_app()
        status, a = post(app, "item", ITEM)
        _, b = post(app, "item", ITEM)
        self.assertEqual(status, 200)
        self.assertEqual(a, b)
        self.assertTrue(a["checker"]["agrees"])
        self.assertTrue(a["image"].startswith("data:image/png;base64,"))
        self.assertNotIn("scene", a)
        self.assertEqual((a["seed"], a["index"]), (7, 0))

    def test_corrupted_image_is_caught(self):
        app, _ = make_app()
        status, m = post(app, "mutate", ITEM)
        self.assertEqual(status, 200)
        self.assertTrue(m["caught"])
        self.assertNotEqual(m["checker_read"], m["label"])


class Asking(unittest.TestCase):
    def test_operator_key_goes_only_to_google_with_an_allow_listed_model_and_a_token_ceiling(self):
        transport = FakeTransport(gemini_reply("ANSWER: Z"))
        app, _ = make_app(transport)
        status, out = post(app, "ask", hosted())
        self.assertEqual(status, 200)
        call, secret, _ = transport.calls[0]
        self.assertTrue(call.url.startswith("https://generativelanguage.googleapis.com/"))
        self.assertEqual(call.headers["x-goog-api-key"], OPERATOR_KEY)
        self.assertEqual(call.body["generationConfig"]["maxOutputTokens"], 8192)
        self.assertEqual(secret, OPERATOR_KEY)
        self.assertNotIn(OPERATOR_KEY, json.dumps(out))
        self.assertEqual(post(app, "ask", hosted("gemini-not-listed"))[0], 400)
        self.assertEqual(len(transport.calls), 1)

    def test_hosted_request_cannot_redirect_the_operator_key(self):
        transport = FakeTransport(gemini_reply("ANSWER: Z"))
        app, _ = make_app(transport)
        data = hosted()
        data["key"] = SECRET
        data["model"]["base_url"] = "https://attacker.example/v1"
        self.assertEqual(post(app, "ask", data)[0], 200)
        call, secret, _ = transport.calls[0]
        self.assertTrue(call.url.startswith("https://generativelanguage.googleapis.com/"))
        self.assertEqual(secret, OPERATOR_KEY)
        self.assertNotIn(SECRET, json.dumps(call.headers) + json.dumps(call.body))

    def test_operator_provider_errors_are_not_shown_to_visitors(self):
        app, _ = make_app(FakeTransport(error=ApiError("The provider answered HTTP 429: quota for project-123 exceeded", 502)))
        _, out = post(app, "ask", hosted())
        self.assertIn("HTTP 429", out["error"])
        self.assertNotIn("project-123", out["error"])

    def test_the_answer_never_reaches_the_model_and_the_image_only_when_asked(self):
        transport = FakeTransport(openai_reply("ANSWER: A"))
        app, _ = make_app(transport)
        _, item = post(app, "item", ITEM)
        post(app, "ask", own())
        post(app, "ask", dict(own(), mode="blind"))
        with_image, blind = (json.dumps(c[0].body) for c in transport.calls)
        self.assertIn("image_url", with_image)
        self.assertNotIn("image_url", blind)
        self.assertIn("No image is attached", blind)
        self.assertNotIn('"answer"', with_image)
        self.assertEqual(transport.calls[0][0].body["messages"][0]["content"][0]["text"], item["question"])

    def test_reply_is_graded_deterministically(self):
        app, _ = make_app()
        _, item = post(app, "item", ITEM)
        for text, correct in ((f"ANSWER: {item['answer']}", True), ("ANSWER: ?", False)):
            app, _ = make_app(FakeTransport(openai_reply(text)))
            _, out = post(app, "ask", own())
            self.assertIs(out["correct"], correct)
            self.assertIsNone(out["error"])

    def test_visitor_key_is_sent_once_and_never_echoed(self):
        transport = FakeTransport(error=ApiError("The provider answered HTTP 401: bad key [key removed]", 502))
        app, _ = make_app(transport)
        status, out = post(app, "ask", own())
        self.assertEqual(status, 200)
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(transport.calls[0][1], SECRET)        # the transport is told what to scrub
        self.assertIn("[key removed]", out["error"])
        self.assertNotIn(SECRET, json.dumps(out))
        self.assertEqual(transport.calls[0][0].headers["authorization"], "Bearer " + SECRET)
        self.assertFalse(out["correct"])

    def test_failed_or_odd_replies_are_errors_not_wrong_answers_and_never_500(self):
        for reply in (openai_reply(""), openai_reply(None), openai_reply(5), openai_reply({"a": 1}), {}, {"choices": []},
                      openai_reply([{"text": 3}])):
            app, _ = make_app(FakeTransport(reply))
            status, out = post(app, "ask", own())
            self.assertEqual(status, 200, reply)
            self.assertTrue(out["error"], reply)
            self.assertFalse(out["parse_ok"])

    def test_huge_or_hostile_replies_are_cut_before_grading(self):
        for text in ("\n" * 2_000_000, "9" * 50_000, "ANSWER: " + "9" * 7000, "1x" * 30_000):
            app, _ = make_app(FakeTransport(openai_reply(text)))
            status, out = post(app, "ask", own())
            self.assertEqual(status, 200)
            self.assertLessEqual(len(out["reply"]), 8100)

    def test_a_long_reply_is_graded_on_its_final_answer_line(self):
        app, _ = make_app()
        _, item = post(app, "item", ITEM)
        app, _ = make_app(FakeTransport(openai_reply("thinking aloud\n" * 2000 + f"ANSWER: {item['answer']}")))
        _, out = post(app, "ask", own())
        self.assertTrue(out["correct"])

    def test_custom_endpoint_is_validated_and_never_retried(self):
        transport = FakeTransport(openai_reply("ANSWER: A"))
        app, _ = make_app(transport)
        self.assertEqual(post(app, "ask", own("custom", base_url="https://api.example.com/v1"))[0], 200)
        call, _, allow_retry = transport.calls[0]
        self.assertEqual(call.url, "https://api.example.com/v1/chat/completions")
        self.assertFalse(allow_retry)
        self.assertEqual(transport.deadlines, [20.0])              # less time than a known provider gets
        post(app, "ask", own())
        self.assertEqual((transport.calls[1][2], transport.deadlines[1]), (True, None))
        for bad in ("http://api.example.com/v1", "https://user:pw@api.example.com/v1", "https://api.example.com:8443/v1",
                    "https://api.example.com/v1?x=1", "https://a b/v1", "ftp://x", ""):
            self.assertEqual(post(app, "ask", own("custom", base_url=bad))[0], 400, bad)
        self.assertEqual(len(transport.calls), 2)

    def test_every_provider_builds_a_call_and_reads_its_own_reply(self):
        replies = dict(gemini=gemini_reply("hi"), anthropic={"content": [{"type": "thinking"}, {"type": "text", "text": "hi"}]})
        for name, provider in PROVIDERS.items():
            call = provider.request("model-1", SECRET, "question", b"png", max_tokens=100, base_url="https://h.example/v1")
            self.assertIsInstance(call, Call)
            self.assertTrue(call.url.startswith("https://"))
            self.assertIn(SECRET, json.dumps(call.headers))
            self.assertNotIn(SECRET, call.url + json.dumps(call.body))
            self.assertEqual(provider.reply_text(replies.get(name, openai_reply("hi"))), "hi")
            with self.assertRaises(ReplyFormatError):
                provider.reply_text({"unexpected": True})
        self.assertEqual(PROVIDERS["anthropic"].request("m", SECRET, "q", None).body["max_tokens"], 1024)
        self.assertNotIn("generationConfig", PROVIDERS["gemini"].request("m", SECRET, "q", None).body)


class Limits(unittest.TestCase):
    def test_per_visitor_limit_on_the_operator_key_and_window_reset(self):
        app, clock = make_app(hosted_per_visitor_hour=2)
        self.assertEqual([post(app, "ask", hosted())[0] for _ in range(3)], [200, 200, 429])
        self.assertEqual(post(app, "ask", hosted(), address="203.0.113.6")[0], 200)
        self.assertEqual(post(app, "ask", own())[0], 200)          # own key is not charged to the hosted budget
        clock[0] += 3601
        self.assertEqual(post(app, "ask", hosted())[0], 200)

    def test_global_limit_on_the_operator_key(self):
        app, _ = make_app(hosted_global_hour=2)
        codes = [post(app, "ask", hosted(), address=f"203.0.113.{i}")[0] for i in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_global_counter_survives_a_flood_of_visitors(self):
        limiter = RateLimiter(clock=lambda: 0.0, max_keys=5)
        limiter.check_total("hosted", 1)
        for i in range(50):
            limiter.check("all", f"visitor-{i}", 10)
        with self.assertRaises(ApiError):
            limiter.check_total("hosted", 1)

    def test_every_model_call_counts_against_the_per_visitor_ask_limit(self):
        app, _ = make_app(asks_per_visitor_hour=2)
        self.assertEqual([post(app, "ask", own())[0] for _ in range(3)], [200, 200, 429])
        self.assertEqual(post(app, "item", ITEM)[0], 200)

    def test_limiter_is_safe_under_concurrent_use(self):
        limiter, errors = RateLimiter(max_keys=3), []

        def hammer(n):
            try:
                for i in range(2000):
                    limiter.check("b", f"{n}-{i}", 5)
            except Exception as e:        # pragma: no cover - the failure being tested for
                errors.append(e)
        threads = [threading.Thread(target=hammer, args=(n,)) for n in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])

    def test_a_refused_request_does_not_use_up_the_hosted_budget(self):
        app, _ = make_app(hosted_per_visitor_hour=1)
        self.assertEqual(post(app, "ask", hosted("gemini-not-listed"))[0], 400)
        self.assertEqual(post(app, "ask", hosted())[0], 200)

    def test_ipv6_visitors_are_counted_per_64_and_old_keys_are_evicted_one_at_a_time(self):
        self.assertEqual(visitor_key("2001:db8:1:2::1"), visitor_key("2001:db8:1:2:ffff::9"))
        self.assertNotEqual(visitor_key("2001:db8:1:2::1"), visitor_key("2001:db8:1:3::1"))
        self.assertEqual(visitor_key("::ffff:203.0.113.5"), "203.0.113.5")
        self.assertEqual(visitor_key("garbage"), "unknown")
        limiter = RateLimiter(clock=lambda: 0.0, max_keys=3)
        limiter.check("b", "heavy", 1)
        for i in range(2):
            limiter.check("b", f"v{i}", 1)
        with self.assertRaises(ApiError):                  # touching a key keeps it; it is still limited
            limiter.check("b", "heavy", 1)
        limiter.check("b", "v2", 1)
        with self.assertRaises(ApiError):
            limiter.check("b", "heavy", 1)

    def test_settings_survive_bad_environment_values(self):
        s = Settings.from_env({"HOSTED_PER_HOUR": "lots", "HOSTED_MODELS": "ok-model, bad/model,,", "GEMINI_API_KEY": " k "})
        self.assertEqual((s.hosted_per_visitor_hour, s.hosted_models, s.hosted_key), (600, ("ok-model",), "k"))


class Transport(unittest.TestCase):
    def test_only_public_addresses_pass(self):
        for a in ("8.8.8.8", "2606:4700:4700::1111"):
            self.assertTrue(is_public(a), a)
        for a in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.1.1", "0.0.0.0", "::1", "fe80::1", "fc00::1",
                  "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::", "100.64.0.1", "::7f00:1", "fec0::1",
                  "ff02::1", "224.0.0.1"):
            self.assertFalse(is_public(a), a)

    def test_endpoint_shape(self):
        self.assertEqual(check_endpoint("https://api.example.com/v1").hostname, "api.example.com")
        for bad in ("http://x.example", "https://x.example:444", "https://u@x.example", "https://x.example/?a=1",
                    "https://x.example/#f", "https://x.exa mple", "https://x.example/\n", "x" * 400, None):
            with self.assertRaises(ApiError):
                check_endpoint(bad)

    def test_private_host_is_refused_before_any_connection(self):
        def resolver(host):
            raise ApiError("The endpoint must be on the public internet.")
        transport = HttpsTransport(resolver=resolver)
        transport._once = lambda *a: self.fail("connected to a refused host")
        with self.assertRaises(ApiError):
            transport.post_json(Call("https://intranet.example/v1", {}, {}), secret=SECRET)

    def test_resolver_refuses_a_host_with_any_private_address(self):
        def answers(*addresses):
            return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, 443)) for a in addresses]
        with mock.patch("socket.getaddrinfo", return_value=answers("2606:4700:4700::1111", "8.8.8.8")):
            self.assertEqual(resolve_public("ok.example"), "8.8.8.8")            # IPv4 preferred
        for mixed in (("8.8.8.8", "127.0.0.1"), ("10.0.0.1",), ("8.8.8.8", "::1"), ()):
            with mock.patch("socket.getaddrinfo", return_value=answers(*mixed)):
                with self.assertRaises(ApiError):
                    resolve_public("rebind.example")
        with mock.patch("socket.getaddrinfo", side_effect=OSError):
            with self.assertRaises(ApiError):
                resolve_public("missing.example")

    def test_deeply_nested_reply_is_an_error_not_a_crash(self):
        for status in (200, 500):
            transport, _ = self.run_with([(status, b"[" * 200_000)])
            with self.assertRaises(ApiError):
                transport.post_json(Call("https://x.example/v1", {}, {}), secret="", allow_retry=False)

    def run_with(self, responses, **kw):
        transport = HttpsTransport(resolver=lambda host: "203.0.113.9", **kw)
        seen = []
        transport._once = lambda *a: (seen.append(a[1]), responses[len(seen) - 1])[1]
        return transport, seen

    def test_retry_only_on_overload_and_only_when_allowed(self):
        ok = (200, b'{"a": 1}')
        transport, seen = self.run_with([(503, b""), ok])
        self.assertEqual(transport.post_json(Call("https://x.example/v1", {}, {}), secret=""), {"a": 1})
        self.assertEqual(seen, ["203.0.113.9", "203.0.113.9"])       # the checked address is the one used
        transport, seen = self.run_with([(503, b"busy"), ok])
        with self.assertRaises(ApiError):
            transport.post_json(Call("https://x.example/v1", {}, {}), secret="", allow_retry=False)
        self.assertEqual(len(seen), 1)

    def test_errors_redirects_oversize_and_non_json_are_refused_and_scrubbed(self):
        call = Call("https://x.example/v1", {}, {})
        cases = [(401, json.dumps({"error": {"message": f"bad key {SECRET}"}}).encode()), (302, b""),
                 (200, b"<html>"), (200, b"[1]"), (200, b"x" * 300_000)]
        for status, raw in cases:
            transport, seen = self.run_with([(status, raw)])
            with self.assertRaises(ApiError) as caught:
                transport.post_json(call, secret=SECRET)
            self.assertNotIn(SECRET, str(caught.exception))
            self.assertEqual(len(seen), 1)


@unittest.skipUnless(shutil.which("openssl"), "needs the openssl command to make a test certificate")
class RealConnection(unittest.TestCase):
    """The real HttpsTransport against a TLS server on this machine. Nothing leaves the loopback interface."""
    HOST = "provider.test"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cert, key = Path(cls.tmp.name) / "cert.pem", Path(cls.tmp.name) / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-keyout", str(key),
                        "-out", str(cert), "-subj", f"/CN={cls.HOST}", "-addext", f"subjectAltName=DNS:{cls.HOST}"],
                       check=True, capture_output=True)
        cls.server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cls.server_tls.load_cert_chain(cert, key)
        cls.client_tls = ssl.create_default_context(cafile=str(cert))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def serve(self, respond):
        """Start a one-connection server; `respond(conn, request_bytes)` writes the reply."""
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)
        self.requests = []

        def run():
            try:
                raw, _ = listener.accept()
                with self.server_tls.wrap_socket(raw, server_side=True) as conn:
                    data = b""
                    while b"\r\n\r\n" not in data:
                        data += conn.recv(65536)
                    head, _, body = data.partition(b"\r\n\r\n")
                    length = int(next(line.split(b":")[1] for line in head.split(b"\r\n")
                                      if line.lower().startswith(b"content-length")))
                    while len(body) < length:          # read the whole request, or closing resets the connection
                        body += conn.recv(65536)
                    data = head + b"\r\n\r\n" + body
                    self.requests.append(data)
                    respond(conn)
            except (OSError, ssl.SSLError):
                pass
        threading.Thread(target=run, daemon=True).start()
        return listener.getsockname()[1]

    def transport(self, port, resolved="127.0.0.1", **kw):
        self.resolved = []
        return HttpsTransport(resolver=lambda host: (self.resolved.append(host), resolved)[1],
                              tls_context=self.client_tls, port=port, **kw)

    @staticmethod
    def http(body, status="200 OK", extra=""):
        return f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\n{extra}Connection: close\r\n\r\n".encode() + body

    def test_connects_to_the_checked_address_and_verifies_the_host_name(self):
        port = self.serve(lambda conn: conn.sendall(self.http(b'{"ok": true}')))
        # "provider.test" does not exist in DNS: the call can only succeed by dialling the resolver's answer.
        out = self.transport(port).post_json(Call(f"https://{self.HOST}/v1/chat", {"authorization": "Bearer k"}, {"q": 1}),
                                             secret="k")
        self.assertEqual(out, {"ok": True})
        self.assertEqual(self.resolved, [self.HOST])
        request = self.requests[0].decode().lower()
        self.assertTrue(request.startswith("post /v1/chat http/1.1"))
        self.assertIn(f"host: {self.HOST}", request)

    def test_certificate_for_another_name_is_rejected(self):
        port = self.serve(lambda conn: conn.sendall(self.http(b"{}")))
        with self.assertRaises(ApiError):
            self.transport(port).post_json(Call("https://other.test/v1", {}, {}), secret="", allow_retry=False)
        self.assertEqual(self.requests, [])                    # nothing was sent, so no key could leak

    def test_redirect_is_not_followed(self):
        port = self.serve(lambda conn: conn.sendall(self.http(b"", "307 Temporary Redirect",
                                                              "Location: https://169.254.169.254/\r\n")))
        with self.assertRaises(ApiError) as caught:
            self.transport(port).post_json(Call(f"https://{self.HOST}/v1", {}, {}), secret="")
        self.assertIn("redirect", str(caught.exception))
        self.assertEqual(len(self.requests), 1)

    def test_oversized_reply_is_cut_off(self):
        port = self.serve(lambda conn: conn.sendall(self.http(b"x" * 2_000_000)))
        with self.assertRaises(ApiError) as caught:
            self.transport(port, max_bytes=10_000).post_json(Call(f"https://{self.HOST}/v1", {}, {}), secret="")
        self.assertIn("too large", str(caught.exception))

    def drip(self, payload):
        def respond(conn):
            for byte in payload:
                conn.sendall(bytes([byte]))
                time.sleep(0.2)
        return respond

    def test_deadline_holds_against_a_server_that_drips_the_body_or_the_headers(self):
        slow_body = self.drip(b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n" + b" " * 500)
        slow_head = self.drip(b"HTTP/1.1 200 OK\r\nX-Pad: " + b"a" * 500)
        for respond in (slow_body, slow_head):
            port = self.serve(respond)
            started = time.monotonic()
            with self.assertRaises(ApiError) as caught:
                self.transport(port, deadline_seconds=30).post_json(
                    Call(f"https://{self.HOST}/v1", {}, {}), secret="", deadline_seconds=1.5)
            self.assertLess(time.monotonic() - started, 4)
            self.assertEqual(caught.exception.status, 504)


class Rule(unittest.TestCase):
    def test_level_passed(self):
        self.assertTrue(level_passed(3, 4, 0.2))
        self.assertFalse(level_passed(2, 4, 0.2))
        self.assertFalse(level_passed(3, 4, 0.6))        # 75% is not 25 points above 60% chance
        self.assertFalse(level_passed(0, 0, 0.0))


if __name__ == "__main__":
    unittest.main()
