"""Configuration loading: YAML + env overrides. No secrets in code."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from src.marketdata.trading_calendar import extra_holidays_from_config

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"


def load_config(path: str | os.PathLike | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        raise FileNotFoundError(f"Config not found: {cfg_path}")
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg: dict[str, Any] = yaml.safe_load(f) or {}
    try:
        extra_holidays_from_config(cfg)
    except ValueError as e:
        raise ValueError(f"invalid config {cfg_path}: {e}") from e

    # Minimal env overrides (explicit, no secrets).
    # Example: MYSTOCKBOT_CAPITAL=100000
    if os.getenv("MYSTOCKBOT_CAPITAL"):
        try:
            cfg.setdefault("risk", {})["default_capital"] = float(os.environ["MYSTOCKBOT_CAPITAL"])
        except ValueError:
            pass
    if os.getenv("MYSTOCKBOT_DB"):
        cfg.setdefault("storage", {})["sqlite_path"] = os.environ["MYSTOCKBOT_DB"]
    return cfg


def get_watchlist(cfg: dict[str, Any]) -> list[dict[str, str]]:
    return list(cfg.get("watchlist", []))
