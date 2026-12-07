"""Login-failure throttle: N failures per key inside a window. In-memory, so per-process;
a multi-instance deployment should move this to Redis or the database (see docs/limitations)."""
import time
from collections import defaultdict, deque


class LoginThrottle:
    def __init__(self, max_failures=5, window_s=15 * 60, clock=time.monotonic):
        self.max, self.window, self.clock = max_failures, window_s, clock
        self._fails: dict[str, deque] = defaultdict(deque)

    def _prune(self, key):
        q, now = self._fails[key], self.clock()
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def retry_after(self, key) -> int:
        """Seconds until another attempt is allowed (0 = allowed now)."""
        q = self._prune(key)
        return 0 if len(q) < self.max else max(1, int(self.window - (self.clock() - q[0])))

    def record_failure(self, key):
        self._prune(key).append(self.clock())

    def reset(self, key):
        self._fails.pop(key, None)

    def clear_all(self):
        self._fails.clear()


login_throttle = LoginThrottle()
