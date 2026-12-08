"""Sliding-window rate limiter, held in memory.

Serverless instances do not share memory, so this is a brake on overuse, not a
hard quota. The server holds no API key, so there is no spend of its own to cap.
"""
from __future__ import annotations

import ipaddress
import threading
import time
from collections import OrderedDict, deque
from typing import Callable

from .errors import ApiError

WINDOW_SECONDS = 3600


def visitor_key(address: str) -> str:
    """Identify a visitor by address. IPv6 visitors are grouped by /64, the unit one customer controls."""
    try:
        ip = ipaddress.ip_address(address.strip())
    except ValueError:
        return "unknown"
    if ip.version == 6:
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.IPv6Network((int(ip) >> 64 << 64, 64)).network_address) + "/64"
    return str(ip)


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.time, max_keys: int = 20_000):
        self._clock = clock
        self._max_keys = max_keys
        self._lock = threading.Lock()
        self._visitors: OrderedDict[tuple, deque] = OrderedDict()

    def check(self, bucket: str, who: str, limit: int) -> None:
        """Count one use, or raise ApiError(429) when `who` has used up `limit` this hour."""
        with self._lock:
            key = (bucket, who)
            hits = self._visitors.setdefault(key, deque())
            self._visitors.move_to_end(key)
            self._count(hits, limit)
            while len(self._visitors) > self._max_keys:   # forget the least recently seen, never everyone at once
                self._visitors.popitem(last=False)

    def _count(self, hits: deque, limit: int) -> None:
        now = self._clock()
        while hits and hits[0] <= now - WINDOW_SECONDS:
            hits.popleft()
        if len(hits) >= limit:
            raise ApiError("Rate limit reached for this hour. Try again later.", 429)
        hits.append(now)
