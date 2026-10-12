"""Config tests."""
from pathlib import Path

from src.config import get_watchlist, load_config

ROOT = Path(__file__).resolve().parent.parent


def test_config_loads():
    cfg = load_config(ROOT / "config.yaml")
    assert cfg["app"]["mode"] == "research-only"
    assert cfg["strategy"]["version"] == "0.1.0"
    assert cfg["risk"]["max_position_pct"] > 0


def test_watchlist_has_five():
    cfg = load_config(ROOT / "config.yaml")
    wl = get_watchlist(cfg)
    assert len(wl) >= 5
    assert all("symbol" in w and "exchange" in w for w in wl)
