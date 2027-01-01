#!/usr/bin/env python3
"""Benchmark the C++ analytics engine against the Python implementation.

Generates a deterministic price series, verifies both implementations agree
(within rounding), and reports wall-clock time per risk_snapshot call.

Usage:
    cmake -S cpp -B cpp/build -DCMAKE_BUILD_TYPE=Release
    cmake --build cpp/build
    python3 scripts/benchmark_analytics.py --binary cpp/build/riskdesk-analytics
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.analytics import risk_snapshot  # noqa: E402


def generate(points: int) -> list[float]:
    prices, price = [], 100.0
    for j in range(points):
        price *= 1.0 + 0.001 * math.sin(j * 0.37) + 0.0004 * math.cos(j * 1.13)
        prices.append(price)
    return prices


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", default="cpp/build/riskdesk-analytics")
    parser.add_argument("--points", type=int, default=10000)
    parser.add_argument("--iterations", type=int, default=200)
    args = parser.parse_args()

    prices = generate(args.points)

    start = time.perf_counter()
    for _ in range(args.iterations):
        python_result = risk_snapshot(prices, 25000.0, 100000.0)
    python_seconds = time.perf_counter() - start

    start = time.perf_counter()
    completed = subprocess.run(
        [args.binary, "--generate", str(args.points),
         "--iterations", str(args.iterations)],
        capture_output=True, text=True, check=True,
    )
    cpp_seconds = time.perf_counter() - start
    cpp_result = json.loads(completed.stdout)

    for key, value in python_result.items():
        cpp_value = cpp_result[key]
        if value is None or cpp_value is None:
            assert value is cpp_value, (key, value, cpp_value)
        else:
            assert abs(value - cpp_value) < 0.011, (key, value, cpp_value)

    print(f"points={args.points} iterations={args.iterations}")
    print(f"python: {python_seconds:.4f}s total, "
          f"{python_seconds / args.iterations * 1e6:.1f} us/call")
    print(f"c++ (incl. process start): {cpp_seconds:.4f}s total, "
          f"{cpp_seconds / args.iterations * 1e6:.1f} us/call")
    if cpp_seconds > 0:
        print(f"speedup: {python_seconds / cpp_seconds:.1f}x")
    print(f"results agree: {python_result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
