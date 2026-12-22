"""Micro-benchmark: Python loop vs pandas vs NumPy on the same feature.

This is purely an engineering scale experiment over *synthetic* price rows.
It measures CPU cost of one representative trailing feature calculation:

    sma20_dist[t] = close[t] / mean(close[t-19 .. t]) - 1

for each row t >= 20 (first 20 rows are warm-up). The same synthetic closes
are passed to all three implementations and outputs are verified against the
NumPy reference with np.allclose. No market data, model, or trading logic is
involved.

    python -m src.ml.scale_benchmark
    python -m src.ml.scale_benchmark --sizes 10000,100000,1000000,5000000
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_SCALE_BENCHMARK_RELATIVE_PATH = "reports/scale_benchmark.json"
DEFAULT_SIZES: tuple[int, ...] = (10_000, 100_000, 1_000_000, 5_000_000)
WINDOW = 20
METHODS: tuple[str, ...] = ("python_loop", "pandas_vectorized", "numpy_vectorized")

SCALE_BENCHMARK_WARNING = (
    "All rows are synthetic price series generated only for CPU timing. "
    "These timings measure implementation cost, not market behavior, model "
    "quality or investment results."
)
METHOD_DESCRIPTIONS = {
    "python_loop": (
        "plain Python for-loop over a Python list of floats using a running "
        "20-row sum and preallocated output list"
    ),
    "pandas_vectorized": (
        "pandas.Series.rolling(window=20).mean() on a prebuilt Series, then "
        "close / SMA - 1"
    ),
    "numpy_vectorized": (
        "NumPy float64 cumsum rolling-window sum, then close / SMA - 1"
    ),
}


def resolve_scale_benchmark_path(
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    if path is not None:
        p = Path(path)
        return p if p.is_absolute() else ROOT / p
    env = os.getenv("MYSTOCKBOT_ML_SCALE_BENCHMARK")
    ml_cfg = (cfg or {}).get("ml") or {}
    raw = env or (
        ml_cfg.get("scale_benchmark_path")
        if isinstance(ml_cfg, dict) else None
    )
    raw = raw or DEFAULT_SCALE_BENCHMARK_RELATIVE_PATH
    p = Path(str(raw))
    return p if p.is_absolute() else ROOT / p


def synthetic_closes(rows: int, *, seed: int = 42) -> np.ndarray:
    """Deterministic positive synthetic close series for timing only."""
    if rows <= 0:
        raise ValueError("rows must be positive")
    idx = np.arange(rows, dtype=np.float64)
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, 0.25, size=rows)
    closes = (
        100.0
        + 5.0 * np.sin(idx / 7.0)
        + 2.0 * np.cos(idx / 31.0)
        + noise
    )
    # Keep the synthetic series strictly positive even for unusual seeds.
    return np.maximum(closes, 1.0)


def feature_python_loop(closes_list: list[float], window: int = WINDOW) -> list[float]:
    n = len(closes_list)
    if n <= window:
        return []
    running_sum = 0.0
    for i in range(window):
        running_sum += closes_list[i]
    out = [0.0] * (n - window)
    for i in range(window, n):
        running_sum += closes_list[i] - closes_list[i - window]
        sma = running_sum / window
        out[i - window] = closes_list[i] / sma - 1.0
    return out


def feature_pandas_vectorized(series: pd.Series, window: int = WINDOW) -> np.ndarray:
    sma = series.rolling(window=window).mean().to_numpy(dtype=np.float64)
    closes = series.to_numpy(dtype=np.float64)
    return closes[window:] / sma[window:] - 1.0


def feature_numpy_vectorized(closes: np.ndarray, window: int = WINDOW) -> np.ndarray:
    n = len(closes)
    if n <= window:
        return np.empty(0, dtype=np.float64)
    x = np.asarray(closes, dtype=np.float64)
    cs = np.empty(n + 1, dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(x, out=cs[1:])
    rolling_sum = cs[window + 1:] - cs[1:n - window + 1]
    sma = rolling_sum / float(window)
    return x[window:] / sma - 1.0


def _repeats_for(rows: int, repeats: int | None) -> int:
    if repeats is not None:
        if repeats < 1:
            raise ValueError("repeats must be >= 1")
        return int(repeats)
    if rows <= 10_000:
        return 5
    if rows <= 100_000:
        return 3
    if rows <= 1_000_000:
        return 2
    return 1


def _time_calls(
    fn: Callable[[Any], Any],
    value: Any,
    repeats: int,
) -> tuple[list[float], Any]:
    raw: list[float] = []
    last: Any = None
    for _ in range(repeats):
        start = time.perf_counter()
        last = fn(value)
        raw.append(time.perf_counter() - start)
    return raw, last


def benchmark_feature_calculation(
    sizes: Iterable[int] | None = None,
    *,
    repeats: int | None = None,
    seed: int = 42,
    now: Any = None,
) -> dict[str, Any]:
    """Run the three implementations over the requested synthetic row counts."""
    size_list = [int(s) for s in (sizes if sizes is not None else DEFAULT_SIZES)]
    if not size_list:
        raise ValueError("at least one benchmark size is required")
    if any(s <= WINDOW for s in size_list):
        raise ValueError(f"benchmark sizes must be > {WINDOW}")
    generated_at = (
        now.isoformat() if hasattr(now, "isoformat") else (
            now if isinstance(now, str) and now else datetime.now(timezone.utc).isoformat()
        )
    )

    functions: dict[str, Callable[[Any], Any]] = {
        "python_loop": feature_python_loop,
        "pandas_vectorized": feature_pandas_vectorized,
        "numpy_vectorized": feature_numpy_vectorized,
    }
    results: list[dict[str, Any]] = []
    for rows in size_list:
        rep = _repeats_for(rows, repeats)
        closes = synthetic_closes(rows, seed=seed)
        # Build each method's native input before timing; input conversion is
        # deliberately excluded so all three are timed on the feature math.
        inputs: dict[str, Any] = {
            "python_loop": closes.tolist(),
            "pandas_vectorized": pd.Series(closes),
            "numpy_vectorized": closes.copy(),
        }
        reference = feature_numpy_vectorized(inputs["numpy_vectorized"])
        timings_seconds: dict[str, float] = {}
        raw_timings: dict[str, list[float]] = {}
        max_abs_diff: dict[str, float] = {}
        allclose_map: dict[str, bool] = {}
        rows_per_second: dict[str, float] = {}
        for method in METHODS:
            raw, output = _time_calls(functions[method], inputs[method], rep)
            median = float(statistics.median(raw))
            arr = np.asarray(output, dtype=np.float64)
            if arr.shape != reference.shape:
                diff = float("inf")
                ok = False
            elif arr.size == 0:
                diff = 0.0
                ok = True
            else:
                diff = float(np.max(np.abs(arr - reference)))
                ok = bool(np.allclose(arr, reference, rtol=1e-9, atol=1e-8))
            raw_timings[method] = [round(v, 6) for v in raw]
            timings_seconds[method] = round(median, 6)
            max_abs_diff[method] = round(diff, 12) if math.isfinite(diff) else None
            allclose_map[method] = ok
            rows_per_second[method] = (
                round(rows / median, 2) if median > 0 else None
            )
            del output, arr, raw
        del inputs, reference, closes
        results.append({
            "rows": rows,
            "output_rows": rows - WINDOW,
            "repeats": rep,
            "timings_seconds": timings_seconds,
            "raw_timings_seconds": raw_timings,
            "rows_per_second": rows_per_second,
            "max_abs_diff_vs_numpy": max_abs_diff,
            "allclose_vs_numpy": allclose_map,
            "verified_equal": all(allclose_map.values()),
        })

    return {
        "schema_version": 1,
        "available": True,
        "status": "ok",
        "generated_at": generated_at,
        "synthetic": True,
        "warning": SCALE_BENCHMARK_WARNING,
        "feature": {
            "name": "sma20_dist",
            "formula": (
                "close[t] / mean(close[t-19 .. t]) - 1 for t >= 20 "
                f"(window={WINDOW}, first {WINDOW} rows warm-up)"
            ),
            "window": WINDOW,
            "warmup_rows": WINDOW,
            "method_fairness": (
                "Same synthetic closes per size; native input containers are "
                "built before timing; outputs verified equal with np.allclose."
            ),
        },
        "methods": dict(METHOD_DESCRIPTIONS),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "cpu_count": os.cpu_count(),
        },
        "sizes": size_list,
        "results": results,
    }


def write_scale_benchmark(
    payload: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    out_path = resolve_scale_benchmark_path(cfg, path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, indent=2, allow_nan=False, default=str) + "\n",
        encoding="utf-8",
    )
    return out_path


def _parse_sizes(raw: str | None) -> list[int]:
    if not raw:
        return list(DEFAULT_SIZES)
    out: list[int] = []
    for part in raw.split(","):
        part = part.strip().replace("_", "")
        if not part:
            continue
        out.append(int(part))
    if not out:
        raise ValueError("--sizes must include at least one positive integer")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Scale experiment over synthetic rows: plain Python loop vs "
            "vectorized pandas vs NumPy for the same SMA-distance feature."
        )
    )
    parser.add_argument(
        "--sizes",
        default=None,
        help="comma-separated row counts (default: 10000,100000,1000000,5000000)",
    )
    parser.add_argument(
        "--repeats", type=int, default=None,
        help="override repeats per method (default scales down with size)",
    )
    parser.add_argument("--output", default=None, help="output JSON path")
    parser.add_argument("--config", default=None, help="path to config.yaml")
    args = parser.parse_args(argv)

    cfg: dict[str, Any] | None = None
    if args.config:
        from src.config import load_config
        cfg = load_config(args.config)
    payload = benchmark_feature_calculation(
        _parse_sizes(args.sizes), repeats=args.repeats,
    )
    out_path = write_scale_benchmark(payload, cfg=cfg, path=args.output)
    print(json.dumps({
        "status": payload["status"],
        "warning": payload["warning"],
        "output_path": str(out_path),
        "results": [
            {
                "rows": row["rows"],
                "timings_seconds": row["timings_seconds"],
                "verified_equal": row["verified_equal"],
            }
            for row in payload["results"]
        ],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
