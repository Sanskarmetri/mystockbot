"""Machine-learning research package (scikit-learn, research-only).

No broker, no orders, no live trading. All features use only past/current
daily bars; targets use forward returns only for supervised labels/evaluation.
"""
from .features import FEATURE_COLUMNS, build_feature_frame
from .models import MODEL_NAMES, build_model
from .validation import (
    WalkForwardSplit,
    expanding_walk_forward_splits,
    simulate_strategy,
)

__all__ = [
    "FEATURE_COLUMNS",
    "MODEL_NAMES",
    "WalkForwardSplit",
    "build_feature_frame",
    "build_model",
    "expanding_walk_forward_splits",
    "simulate_strategy",
]
