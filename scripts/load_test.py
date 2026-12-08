"""Bounded read-only HTTP load probe for local or owner-approved deployments."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin
from urllib.request import Request, urlopen


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(len(ordered) * fraction) - 1))
    return ordered[index]


def sample(base_url: str, path: str, timeout: float) -> tuple[int, float]:
    started = time.perf_counter()
    url = urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
    with urlopen(Request(url), timeout=timeout) as response:
        response.read()
        return response.status, (time.perf_counter() - started) * 1000


def run(base_url: str, path: str, requests: int, concurrency: int, timeout: float) -> dict:
    results: list[tuple[int, float]] = []
    failures: list[str] = []
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(sample, base_url, path, timeout) for _ in range(requests)]
        for future in as_completed(futures):
            try:
                results.append(future.result())
            except Exception as exc:  # Result is deliberately summarized without request data.
                failures.append(type(exc).__name__)
    durations = [duration for status, duration in results if status < 500]
    return {
        "url": urljoin(base_url.rstrip("/") + "/", path.lstrip("/")),
        "requests": requests,
        "concurrency": concurrency,
        "completed": len(results),
        "failures": len(failures),
        "failure_types": sorted(set(failures)),
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "p50_ms": round(statistics.median(durations), 2) if durations else None,
        "p95_ms": round(percentile(durations, 0.95), 2) if durations else None,
        "p99_ms": round(percentile(durations, 0.99), 2) if durations else None,
        "max_ms": round(max(durations), 2) if durations else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--path", default="/api/v1/forecast/latest?horizon=1")
    parser.add_argument("--requests", type=int, default=50)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    if not 1 <= args.requests <= 10_000 or not 1 <= args.concurrency <= 100:
        parser.error("requests must be 1..10000 and concurrency must be 1..100")
    result = run(args.base_url, args.path, args.requests, args.concurrency, args.timeout)
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(result["failures"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
