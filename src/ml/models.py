"""Modular scikit-learn model registry (research-only, deterministic).

Each estimator is constructed fresh per walk-forward fold. No data shuffling is
configured anywhere; random_state only fixes model-internal randomness (e.g.
random-forest bootstrap / HistGradientBoosting binning).
"""
from __future__ import annotations

from typing import Any, Callable

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

MODEL_NAMES: tuple[str, ...] = (
    "logistic_regression",
    "random_forest",
    "gradient_boosting",
)


def _logistic_regression() -> Pipeline:
    return Pipeline([
        ("scale", StandardScaler()),
        # lbfgs is deterministic; no sample shuffling.
        ("model", LogisticRegression(max_iter=1000, solver="lbfgs", random_state=42)),
    ])


def _random_forest() -> RandomForestClassifier:
    return RandomForestClassifier(
        n_estimators=150,
        max_depth=5,
        min_samples_leaf=5,
        random_state=42,
        n_jobs=1,
    )


def _gradient_boosting() -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(
        max_iter=120,
        learning_rate=0.05,
        max_depth=4,
        l2_regularization=1.0,
        random_state=42,
    )


MODEL_FACTORIES: dict[str, Callable[[], Any]] = {
    "logistic_regression": _logistic_regression,
    "random_forest": _random_forest,
    "gradient_boosting": _gradient_boosting,
}


def build_model(name: str) -> Any:
    """Return a fresh unfitted estimator for a registered model name."""
    try:
        factory = MODEL_FACTORIES[name]
    except KeyError as e:
        raise ValueError(
            f"unknown model {name!r}; available: {', '.join(MODEL_NAMES)}"
        ) from e
    return factory()


def fit_predict(
    name: str,
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_test: np.ndarray,
) -> np.ndarray:
    """Fit on one chronological train fold and predict the following test fold.

    Degenerate single-class training windows fall back to that majority class
    instead of crashing sklearn's classifiers; predictions remain 0/1 ints.
    """
    y = np.asarray(y_train).astype(int)
    n_test = len(x_test)
    if n_test == 0:
        return np.array([], dtype=int)
    if len(np.unique(y)) < 2:
        fill = int(y[0]) if len(y) else 0
        return np.full(n_test, fill, dtype=int)
    model = build_model(name)
    model.fit(np.asarray(x_train, dtype=float), y)
    pred = np.asarray(model.predict(np.asarray(x_test, dtype=float)), dtype=int)
    return pred
