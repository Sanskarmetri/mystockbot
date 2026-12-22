"""Lightweight stage profiling for the research-only ML pipeline.

Every measured stage records wall-clock time, row counts and memory use so the
pipeline is observable and educational. This module never fetches or invents
market data and has no trading side effects.

Stages (measured as non-overlapping phases where possible):
- fetch: provider fetch when ``--fetch`` runs, and/or stored-bar loading when
  ``--report`` reads SQLite
- feature_build: trailing features + forward relative-return labels
- walk_forward: chronological purged split construction
- training: model fitting/prediction per walk-forward fold
- evaluation: OOS metrics, cost-aware simulations, baselines, robustness and
  the family-wide multiple-testing gate
"""
from __future__ import annotations

import json
import math
import os
import platform
import resource
import sys
import time
import tracemalloc
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pandas as pd

try:  # pragma: no cover - sklearn is a required runtime dependency
    import sklearn
except Exception:  # pragma: no cover
    sklearn = None  # type: ignore[assignment]

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_PROFILE_RELATIVE_PATH = "reports/pipeline_profile.json"
STAGES: tuple[str, ...] = (
    "fetch",
    "feature_build",
    "walk_forward",
    "training",
    "evaluation",
)
# The 5-minute intraday research track is profiled with the same five
# non-overlapping stage names and stored additively under ``intraday`` in the
# profile JSON, leaving the existing daily profile schema untouched.
INTRADAY_STAGES: tuple[str, ...] = STAGES
PROFILE_DISCLAIMER = (
    "Engineering observability only: wall-clock timings and memory vary by "
    "machine, load and allocator; these are pipeline diagnostics, not market "
    "results or investment advice."
)
PROFILE_MEASUREMENT = {
    "wall_clock": (
        "time.perf_counter around instrumented stage calls; stages are kept "
        "non-overlapping (walk-forward = split construction, training = fold "
        "model fits, evaluation = metrics/baselines/gate)."
    ),
    "row_counts": (
        "Aggregated across calls in the stage: rows_in/rows_out plus semantic "
        "row_counts keys (symbols, bars, folds, fits, periods, tests)."
    ),
    "memory": (
        "process max RSS and RSS increment from resource.getrusage (bytes on "
        "macOS, KiB on Linux) for every stage; plus tracemalloc Python "
        "allocation current/peak/increment on lightweight stages. Heavy tree-"
        "model training folds are measured by process RSS only (Python tracing "
        "is paused there to avoid large timing overhead). Values are MB."
    ),
}


def resolve_profile_path(
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    if path is not None:
        p = Path(path)
        return p if p.is_absolute() else ROOT / p
    env = os.getenv("MYSTOCKBOT_ML_PROFILE")
    ml_cfg = (cfg or {}).get("ml") or {}
    raw = env or (ml_cfg.get("profile_path") if isinstance(ml_cfg, dict) else None)
    raw = raw or DEFAULT_PROFILE_RELATIVE_PATH
    p = Path(str(raw))
    return p if p.is_absolute() else ROOT / p


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace(os.sep, "/")
    except Exception:
        return path.name


def _rss_bytes() -> int:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return int(usage)
    return int(usage) * 1024


def _mb(num_bytes: float) -> float:
    return round(max(0.0, float(num_bytes)) / (1024.0 * 1024.0), 4)


@dataclass
class StageHandle:
    """Mutable fields a caller may adjust while inside a measured stage."""

    name: str
    rows_in: int = 0
    rows_out: int = 0
    row_counts: dict[str, int | float] = field(default_factory=dict)
    operation: str = ""


@dataclass
class _Measurement:
    handle: StageHandle
    start_wall: float
    start_current: int
    start_rss: int
    started_trace: bool = False


class PipelineProfiler:
    """Collect stage timings, row counts and memory statistics.

    ``track="daily"`` (default) keeps the original profile contract and stage
    order. Pass ``stage_order=INTRADAY_STAGES, track="intraday_5m"`` for the
    5-minute track; its section is merged into ``reports/pipeline_profile.json``
    under ``intraday`` without rewriting the daily measurements.
    """

    def __init__(
        self,
        *,
        trace_python: bool = True,
        stage_order: tuple[str, ...] | None = None,
        track: str = "daily",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._created_at = time.perf_counter()
        self._created_iso = datetime.now(timezone.utc).isoformat()
        self._stages: dict[str, dict[str, Any]] = {}
        self._trace_python = bool(trace_python)
        self._owned_trace_depth = 0
        self.stage_order: tuple[str, ...] = tuple(stage_order or STAGES)
        if not self.stage_order:
            raise ValueError("stage_order must be non-empty")
        self.track = str(track or "daily")
        self.metadata: dict[str, Any] = dict(metadata or {})

    def close(self) -> None:
        """Stop tracemalloc if a measured stage left it running."""
        if self._owned_trace_depth > 0 and tracemalloc.is_tracing():
            tracemalloc.stop()
        self._owned_trace_depth = 0

    def begin(
        self,
        name: str,
        *,
        rows_in: int = 0,
        rows_out: int = 0,
        row_counts: dict[str, int | float] | None = None,
        operation: str | None = None,
        trace_python: bool | None = None,
    ) -> _Measurement:
        if name not in self.stage_order:
            raise ValueError(
                f"unknown profiling stage {name!r}; expected one of {self.stage_order}"
            )
        want_trace = self._trace_python if trace_python is None else bool(trace_python)
        started_trace = False
        if want_trace and not tracemalloc.is_tracing():
            tracemalloc.start()
            started_trace = True
            self._owned_trace_depth += 1
        if tracemalloc.is_tracing():
            tracemalloc.reset_peak()
            current, _ = tracemalloc.get_traced_memory()
        else:
            current = 0
        handle = StageHandle(
            name=name,
            rows_in=int(rows_in or 0),
            rows_out=int(rows_out or 0),
            row_counts={
                str(k): _clean_number(v)
                for k, v in (row_counts or {}).items()
                if _clean_number(v) is not None
            },
            operation=str(operation or name),
        )
        return _Measurement(
            handle=handle,
            start_wall=time.perf_counter(),
            start_current=int(current),
            start_rss=_rss_bytes(),
            started_trace=started_trace,
        )

    def end(
        self,
        measurement: _Measurement,
        *,
        rows_in: int | None = None,
        rows_out: int | None = None,
        row_counts: dict[str, int | float] | None = None,
    ) -> None:
        handle = measurement.handle
        wall = max(0.0, time.perf_counter() - measurement.start_wall)
        if rows_in is not None:
            handle.rows_in = int(rows_in)
        if rows_out is not None:
            handle.rows_out = int(rows_out)
        for key, value in (row_counts or {}).items():
            cleaned = _clean_number(value)
            if cleaned is not None:
                handle.row_counts[str(key)] = cleaned
        if tracemalloc.is_tracing():
            current, peak = tracemalloc.get_traced_memory()
        else:
            current, peak = 0, 0
        end_rss = _rss_bytes()
        stage = self._stage_bucket(handle.name)
        stage["calls"] += 1
        stage["wall_time_seconds"] += wall
        stage["rows_in"] += handle.rows_in
        stage["rows_out"] += handle.rows_out
        for key, value in handle.row_counts.items():
            stage["row_counts"][key] = stage["row_counts"].get(key, 0) + value
        memory = stage["memory"]
        memory["tracemalloc_peak_mb"] = round(
            max(memory["tracemalloc_peak_mb"], _mb(peak)), 4
        )
        memory["tracemalloc_increment_mb"] = round(
            max(
                memory["tracemalloc_increment_mb"],
                _mb(max(0, int(peak) - measurement.start_current)),
            ),
            4,
        )
        memory["tracemalloc_current_mb"] = round(
            max(memory["tracemalloc_current_mb"], _mb(current)), 4
        )
        memory["process_max_rss_mb"] = round(
            max(memory["process_max_rss_mb"], _mb(end_rss)), 4
        )
        memory["process_max_rss_increment_mb"] = round(
            max(
                memory["process_max_rss_increment_mb"],
                _mb(max(0, end_rss - measurement.start_rss)),
            ),
            4,
        )
        op_name = handle.operation or handle.name
        op = stage["operations"].setdefault(
            op_name,
            {
                "calls": 0,
                "wall_time_seconds": 0.0,
                "rows_in": 0,
                "rows_out": 0,
                "row_counts": {},
            },
        )
        op["calls"] += 1
        op["wall_time_seconds"] += wall
        op["rows_in"] += handle.rows_in
        op["rows_out"] += handle.rows_out
        for key, value in handle.row_counts.items():
            op["row_counts"][key] = op["row_counts"].get(key, 0) + value
        if measurement.started_trace and tracemalloc.is_tracing():
            tracemalloc.stop()
            self._owned_trace_depth = max(0, self._owned_trace_depth - 1)

    @contextmanager
    def stage(
        self,
        name: str,
        *,
        rows_in: int = 0,
        rows_out: int = 0,
        row_counts: dict[str, int | float] | None = None,
        operation: str | None = None,
        trace_python: bool | None = None,
    ) -> Iterator[StageHandle]:
        measurement = self.begin(
            name,
            rows_in=rows_in,
            rows_out=rows_out,
            row_counts=row_counts,
            operation=operation,
            trace_python=trace_python,
        )
        exc_info: tuple[Any, Any, Any] | None = None
        try:
            yield measurement.handle
        except BaseException:
            exc_info = sys.exc_info()
            raise
        finally:
            self.end(measurement)
            del exc_info

    def _stage_bucket(self, name: str) -> dict[str, Any]:
        if name not in self._stages:
            self._stages[name] = {
                "calls": 0,
                "wall_time_seconds": 0.0,
                "rows_in": 0,
                "rows_out": 0,
                "row_counts": {},
                "memory": {
                    "tracemalloc_peak_mb": 0.0,
                    "tracemalloc_increment_mb": 0.0,
                    "tracemalloc_current_mb": 0.0,
                    "process_max_rss_mb": 0.0,
                    "process_max_rss_increment_mb": 0.0,
                },
                "operations": {},
            }
        return self._stages[name]

    def to_dict(self, *, path: Path | None = None) -> dict[str, Any]:
        stages: dict[str, Any] = {}
        for name in self.stage_order:
            bucket = self._stages.get(name)
            if bucket is None or bucket["calls"] == 0:
                stages[name] = {
                    "status": "not_run",
                    "calls": 0,
                    "wall_time_seconds": 0.0,
                    "rows_in": 0,
                    "rows_out": 0,
                    "row_counts": {},
                    "memory": {
                        "tracemalloc_peak_mb": 0.0,
                        "tracemalloc_increment_mb": 0.0,
                        "tracemalloc_current_mb": 0.0,
                        "process_max_rss_mb": 0.0,
                        "process_max_rss_increment_mb": 0.0,
                    },
                    "operations": {},
                }
                continue
            operations = {}
            for op_name, op in bucket["operations"].items():
                operations[op_name] = {
                    "calls": int(op["calls"]),
                    "wall_time_seconds": round(float(op["wall_time_seconds"]), 6),
                    "rows_in": int(op["rows_in"]),
                    "rows_out": int(op["rows_out"]),
                    "row_counts": {
                        k: _clean_number(v)
                        for k, v in sorted(op["row_counts"].items())
                    },
                }
            stages[name] = {
                "status": "measured",
                "calls": int(bucket["calls"]),
                "wall_time_seconds": round(float(bucket["wall_time_seconds"]), 6),
                "rows_in": int(bucket["rows_in"]),
                "rows_out": int(bucket["rows_out"]),
                "row_counts": {
                    k: _clean_number(v)
                    for k, v in sorted(bucket["row_counts"].items())
                },
                "memory": {
                    k: round(float(v), 4) for k, v in bucket["memory"].items()
                },
                "operations": operations,
            }
        total = max(0.0, time.perf_counter() - self._created_at)
        instrumented = sum(stages[s]["wall_time_seconds"] for s in self.stage_order)
        env: dict[str, Any] = {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "sklearn": getattr(sklearn, "__version__", None),
            "cpu_count": os.cpu_count(),
        }
        out: dict[str, Any] = {
            "schema_version": 1,
            "generated_at": self._created_iso,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "profile_path": _display_path(path) if path is not None else None,
            "disclaimer": PROFILE_DISCLAIMER,
            "measurement": dict(PROFILE_MEASUREMENT),
            "environment": env,
            "stage_order": list(self.stage_order),
            "total_wall_time_seconds": round(total, 6),
            "instrumented_stages_wall_time_seconds": round(instrumented, 6),
            "stages": stages,
        }
        if self.track != "daily":
            out["track"] = self.track
            out["metadata"] = _json_clean(self.metadata)
        return out


def _json_clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_clean(v) for v in value]
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        f = float(value)
        return f if math.isfinite(f) else None
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _clean_number(value: Any) -> int | float | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        f = float(value)
        return round(f, 6) if math.isfinite(f) else None
    return None


class _NoopStage(StageHandle):
    pass


@contextmanager
def stage_ctx(
    profiler: PipelineProfiler | None,
    name: str,
    *,
    rows_in: int = 0,
    rows_out: int = 0,
    row_counts: dict[str, int | float] | None = None,
    operation: str | None = None,
    trace_python: bool | None = None,
) -> Iterator[StageHandle]:
    """Run a profiler stage, or yield a mutable no-op handle when disabled."""
    if profiler is None:
        yield _NoopStage(name=name)
        return
    with profiler.stage(
        name,
        rows_in=rows_in,
        rows_out=rows_out,
        row_counts=row_counts,
        operation=operation,
        trace_python=trace_python,
    ) as handle:
        yield handle


def record_stage(
    profiler: PipelineProfiler | None,
    name: str,
    *,
    wall_time_seconds: float,
    rows_in: int = 0,
    rows_out: int = 0,
    row_counts: dict[str, int | float] | None = None,
    operation: str | None = None,
) -> None:
    """Record a stage measured externally (e.g. an already-completed fetch)."""
    if profiler is None:
        return
    measurement = profiler.begin(
        name,
        rows_in=rows_in,
        rows_out=rows_out,
        row_counts=row_counts,
        operation=operation,
    )
    measurement.start_wall = time.perf_counter() - max(0.0, float(wall_time_seconds))
    profiler.end(measurement)


def _load_existing_profile(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else None
    except Exception:
        return None


def write_pipeline_profile(
    profiler: PipelineProfiler,
    *,
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    """Write a profile JSON, preserving the other track section when present.

    Daily writers keep any existing ``intraday`` section; an intraday
    profiler writes its measured section under ``intraday`` while preserving
    the daily stages already in the file. If no daily profile exists yet, a
    not-yet-measured daily skeleton is included so readers get stable keys.
    """
    out_path = resolve_profile_path(cfg, path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    existing = _load_existing_profile(out_path)
    section = profiler.to_dict(path=out_path)
    if profiler.track != "daily":
        base = existing if existing is not None else PipelineProfiler(
            trace_python=False
        ).to_dict(path=out_path)
        base = dict(base)
        base["intraday"] = section
        data = base
    else:
        data = dict(section)
        if existing is not None and isinstance(existing.get("intraday"), dict):
            data["intraday"] = existing["intraday"]
    text = json.dumps(data, indent=2, allow_nan=False) + "\n"
    out_path.write_text(text, encoding="utf-8")
    return out_path


__all__ = [
    "DEFAULT_PROFILE_RELATIVE_PATH",
    "INTRADAY_STAGES",
    "PROFILE_DISCLAIMER",
    "PROFILE_MEASUREMENT",
    "STAGES",
    "PipelineProfiler",
    "StageHandle",
    "record_stage",
    "resolve_profile_path",
    "stage_ctx",
    "write_pipeline_profile",
]
