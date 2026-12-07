"""Per-user sliding-window limiter for LLM calls (in-memory, per process; see docs for multi-instance deployments)."""
import threading
import time
from collections import defaultdict, deque

from ..config import get_settings
from ..errors import AppError


class Limiter:
    def __init__(self, clock=time.monotonic):
        self.clock, self.hits, self.lock = clock, defaultdict(deque), threading.Lock()

    def check(self, key) -> None:
        s = get_settings()
        now = self.clock()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > 3600:
                q.popleft()
            minute = sum(1 for t in q if now - t <= 60)
            if minute >= s.copilot_rate_per_minute:
                wait = max(1, int(60 - (now - [t for t in q if now - t <= 60][0])))
                raise AppError(429, "copilot_rate_limited", f"You're sending messages quickly. Please wait about {wait} seconds.", {"retry_after_seconds": wait})
            if len(q) >= s.copilot_rate_per_hour:
                wait = max(1, int(3600 - (now - q[0])))
                raise AppError(429, "copilot_rate_limited", "Hourly message limit reached. Please try again later.", {"retry_after_seconds": wait})
            q.append(now)

    def clear(self):
        with self.lock:
            self.hits.clear()


limiter = Limiter()
