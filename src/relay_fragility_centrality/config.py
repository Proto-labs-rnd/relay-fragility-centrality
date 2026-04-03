from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
import tomllib
from typing import Any


class ConfigError(ValueError):
    """Raised when analysis configuration is invalid."""


@dataclass(frozen=True)
class AnalysisConfig:
    threshold: float = 0.62
    decay_hit: float = 0.28
    critical_penalty: float = 0.25
    budget: int = 2


_ENV_MAP = {
    "threshold": "RELAY_FRAGILITY_THRESHOLD",
    "decay_hit": "RELAY_FRAGILITY_DECAY_HIT",
    "critical_penalty": "RELAY_FRAGILITY_CRITICAL_PENALTY",
    "budget": "RELAY_FRAGILITY_BUDGET",
}


def _coerce_float(name: str, value: Any) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{name} must be a number, got {value!r}") from exc
    if not 0.0 <= parsed <= 1.0 and name != "budget":
        raise ConfigError(f"{name} must be between 0 and 1, got {parsed}")
    return parsed


def _coerce_budget(value: Any) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"budget must be an integer, got {value!r}") from exc
    if parsed < 0:
        raise ConfigError("budget must be >= 0")
    return parsed


def load_analysis_config(path: str | Path | None = None) -> AnalysisConfig:
    data: dict[str, Any] = {}
    if path is not None:
        payload = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        data = dict(payload.get("analysis", {}))

    merged: dict[str, Any] = {
        "threshold": data.get("threshold", AnalysisConfig.threshold),
        "decay_hit": data.get("decay_hit", AnalysisConfig.decay_hit),
        "critical_penalty": data.get("critical_penalty", AnalysisConfig.critical_penalty),
        "budget": data.get("budget", AnalysisConfig.budget),
    }

    for field, env_key in _ENV_MAP.items():
        if env_key in os.environ:
            merged[field] = os.environ[env_key]

    threshold = _coerce_float("threshold", merged["threshold"])
    decay_hit = _coerce_float("decay_hit", merged["decay_hit"])
    critical_penalty = _coerce_float("critical_penalty", merged["critical_penalty"])
    budget = _coerce_budget(merged["budget"])
    return AnalysisConfig(
        threshold=threshold,
        decay_hit=decay_hit,
        critical_penalty=critical_penalty,
        budget=budget,
    )
