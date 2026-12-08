"""Outbound HTTPS for the live demo: the only code that talks to model providers.

What it guarantees, for every call:
  * https on port 443 only, no credentials in the URL, no query string;
  * the host must resolve to public internet addresses, and the connection is
    made to the very address that was checked (no second DNS lookup), with the
    certificate still verified against the host name;
  * redirects are never followed and system proxy settings are ignored;
  * one overall deadline covers connecting, sending and reading, enforced by a
    watchdog that closes the socket (a per-read timeout alone would let a
    server that drips one byte at a time hold the call open indefinitely);
  * at most `max_bytes` of the reply is read;
  * the caller's secret is removed from any error text.
"""
from __future__ import annotations

import concurrent.futures
import http.client
import ipaddress
import json
import socket
import ssl
import threading
import time
import urllib.parse
from typing import Callable, Protocol

from ..providers import Call
from .errors import ApiError

RETRY_STATUS = (429, 500, 502, 503, 529)
_BLOCKED_V6 = tuple(ipaddress.ip_network(n) for n in (
    "64:ff9b::/96", "64:ff9b:1::/48",     # NAT64: public-looking wrappers around IPv4 addresses
    "2002::/16", "2001::/32",             # 6to4 and Teredo, which also embed IPv4 addresses
    "::/96", "fec0::/10",                 # IPv4-compatible and site-local (both deprecated)
))
_DNS = concurrent.futures.ThreadPoolExecutor(max_workers=16, thread_name_prefix="dns")


class Transport(Protocol):
    def post_json(self, call: Call, *, secret: str, allow_retry: bool = True,
                  deadline_seconds: float | None = None) -> dict: ...


def scrub(text: str, secret: str) -> str:
    """Remove a secret from text that is about to leave the server."""
    return text.replace(secret, "[key removed]") if secret else text


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        if ip.ipv4_mapped:
            return is_public(str(ip.ipv4_mapped))
        if any(ip in net for net in _BLOCKED_V6):
            return False
    return ip.is_global and not ip.is_multicast


def check_endpoint(url: str) -> urllib.parse.SplitResult:
    """Validate the shape of an outbound URL. Raises ApiError when it is not acceptable."""
    if not isinstance(url, str) or len(url) > 300 or any(c.isspace() or ord(c) < 0x21 or ord(c) > 0x7e for c in url):
        raise ApiError("The endpoint URL is not valid.")
    try:
        u = urllib.parse.urlsplit(url)
        port = u.port
    except ValueError:
        raise ApiError("The endpoint URL is not valid.") from None
    if u.scheme != "https" or not u.hostname or u.username or u.password or port not in (None, 443):
        raise ApiError("The endpoint must be a plain https:// URL on the default port.")
    if u.query or u.fragment:
        raise ApiError("The endpoint URL must not contain a query string or fragment.")
    return u


def resolve_public(host: str, timeout: float = 5.0) -> str:
    """Resolve a host and return one address, refusing any host with a non-public address."""
    future = _DNS.submit(socket.getaddrinfo, host, 443, proto=socket.IPPROTO_TCP)
    try:
        infos = future.result(timeout=timeout)
    except (OSError, concurrent.futures.TimeoutError, UnicodeError):
        future.cancel()
        raise ApiError("The endpoint host could not be found.") from None
    addresses = [info[4][0] for info in infos]
    if not addresses or not all(is_public(a) for a in addresses):
        raise ApiError("The endpoint must be on the public internet.")
    return sorted(addresses, key=lambda a: ":" in a)[0]          # IPv4 first when both exist


class _PinnedConnection(http.client.HTTPSConnection):
    """Connects to a fixed, already-checked address; TLS still verifies the host name."""

    def __init__(self, host: str, address: str, port: int, timeout: float, context: ssl.SSLContext):
        super().__init__(host, port, timeout=timeout, context=context)
        self._address, self._tls, self._raw = address, context, None

    def connect(self):
        self._raw = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._tls.wrap_socket(self._raw, server_hostname=self.host)

    def kill(self):
        """Close the socket from another thread, which unblocks any read or handshake in progress."""
        for sock in (self.sock, self._raw):
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sock.close()
                except OSError:
                    pass


class HttpsTransport:
    def __init__(self, resolver: Callable[[str], str] = resolve_public, deadline_seconds: float = 45.0,
                 max_bytes: int = 262_144, clock: Callable[[], float] = time.monotonic,
                 tls_context: ssl.SSLContext | None = None, port: int = 443):
        self._resolve, self._deadline, self._max_bytes, self._clock = resolver, deadline_seconds, max_bytes, clock
        self._tls = tls_context or ssl.create_default_context()
        self._port = port                  # always 443 in production; tests use a local port

    def post_json(self, call: Call, *, secret: str, allow_retry: bool = True,
                  deadline_seconds: float | None = None) -> dict:
        url = check_endpoint(call.url)
        address = self._resolve(url.hostname)
        deadline = self._clock() + min(self._deadline, deadline_seconds or self._deadline)
        data = json.dumps(call.body).encode()
        headers = {"content-type": "application/json", "accept": "application/json",
                   "user-agent": "breakpoint-demo", **call.headers}
        for attempt in (0, 1):
            status, raw = self._once(url, address, headers, data, deadline, secret)
            if status in RETRY_STATUS and attempt == 0 and allow_retry and deadline - self._clock() > 20:
                time.sleep(1.5)
                continue
            break
        if 300 <= status < 400:
            raise ApiError("The provider tried to redirect the request, which is not followed.", 502)
        if status >= 400:
            raise ApiError(scrub(f"The provider answered HTTP {status}: {_error_detail(raw)}", secret)[:400], 502)
        if len(raw) > self._max_bytes:
            raise ApiError("The provider's reply was too large to accept.", 502)
        try:
            parsed = json.loads(raw)
        except (ValueError, RecursionError):
            raise ApiError("The provider's reply was not JSON.", 502) from None
        if not isinstance(parsed, dict):
            raise ApiError("The provider's reply was not in the expected format.", 502)
        return parsed

    def _once(self, url, address, headers, data, deadline, secret) -> tuple[int, bytes]:
        left = deadline - self._clock()
        if left <= 1:
            raise ApiError("The provider took too long to answer.", 504)
        conn = _PinnedConnection(url.hostname, address, self._port, left, self._tls)
        expired = threading.Event()
        watchdog = threading.Timer(left, lambda: (expired.set(), conn.kill()))
        watchdog.daemon = True
        watchdog.start()
        try:
            conn.request("POST", url.path or "/", body=data, headers=headers)
            resp = conn.getresponse()
            chunks, size = [], 0
            while size <= self._max_bytes:
                if expired.is_set():       # the watchdog closes the socket; this covers buffered data
                    raise TimeoutError
                chunk = resp.read(min(65_536, self._max_bytes + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            return resp.status, b"".join(chunks)
        except (OSError, http.client.HTTPException, AttributeError) as e:
            # AttributeError: http.client touching a socket the watchdog has just closed
            if expired.is_set() or isinstance(e, TimeoutError):
                raise ApiError("The provider took too long to answer.", 504) from None
            if isinstance(e, AttributeError):
                raise
            raise ApiError(scrub(f"The provider could not be reached ({type(e).__name__}).", secret), 502) from None
        finally:
            watchdog.cancel()
            conn.close()


def _error_detail(raw: bytes) -> str:
    """Pull the human-readable message out of a provider's error body."""
    text = raw[:2000].decode(errors="replace")
    try:
        err = json.loads(raw).get("error")
        if isinstance(err, dict):
            return str(err.get("message", text))
        return str(err or text)
    except (ValueError, AttributeError, RecursionError):
        return text
