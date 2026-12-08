"""Small dependency-free request telemetry for logs and health diagnostics."""

from __future__ import annotations

import threading
import time
from collections import Counter
from typing import Any


class RequestMetrics:
    """Track process-local request health without recording user or query data."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at = time.time()
        self._total = 0
        self._in_flight = 0
        self._errors = 0
        self._total_duration_ms = 0.0
        self._max_duration_ms = 0.0
        self._statuses: Counter[str] = Counter()

    def start(self) -> None:
        with self._lock:
            self._in_flight += 1

    def finish(self, status_code: int, duration_ms: float) -> None:
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)
            self._total += 1
            self._errors += int(status_code >= 500)
            self._total_duration_ms += duration_ms
            self._max_duration_ms = max(self._max_duration_ms, duration_ms)
            self._statuses[f"{status_code // 100}xx"] += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            average = self._total_duration_ms / self._total if self._total else 0.0
            return {
                "scope": "current_process",
                "uptime_seconds": round(max(0.0, time.time() - self._started_at), 1),
                "total_requests": self._total,
                "in_flight_requests": self._in_flight,
                "server_error_responses": self._errors,
                "average_duration_ms": round(average, 2),
                "max_duration_ms": round(self._max_duration_ms, 2),
                "status_classes": dict(sorted(self._statuses.items())),
            }


request_metrics = RequestMetrics()
