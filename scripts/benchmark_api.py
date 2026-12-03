"""Measure real sequential HTTP latency against a running local FlowCast API."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from urllib.request import Request, urlopen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--samples", type=int, default=20)
    args = parser.parse_args()
    if args.samples < 2:
        parser.error("--samples must be at least 2")
    cases = [(f"forecast_{h}h", f"/api/v1/forecast/latest?horizon={h}", None)
             for h in (1, 3, 6, 12, 24)] + [
        ("history_72", "/api/v1/history?limit=72", None),
        ("model_metadata", "/api/v1/model", None),
        ("shap", "/api/v1/forecast/explain/shap", None),
        ("scenario", "/api/v1/scenarios/weather", {"rain_1h": 10}),
        ("monitoring", "/api/v1/system/monitoring", None),
    ]
    results = {}
    for name, path, payload in cases:
        times = []
        body = json.dumps(payload).encode() if payload else None
        for _ in range(args.samples + 1):
            request = Request(args.base_url + path, data=body,
                              headers={"Content-Type": "application/json"})
            start = time.perf_counter()
            with urlopen(request, timeout=30) as response:
                json.load(response)
                assert response.status == 200
            times.append((time.perf_counter() - start) * 1000)
        warm = sorted(times[1:])
        results[name] = {
            "first_request_ms": round(times[0], 3),
            "median_ms": round(statistics.median(warm), 3),
            "p95_ms": round(warm[math.ceil(len(warm) * .95) - 1], 3),
            "samples": len(warm),
        }
    print(json.dumps({"transport": "sequential localhost HTTP, one warm-up per route",
                      "results": results}, indent=2))


if __name__ == "__main__":
    main()
