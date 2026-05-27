from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

# Module-level cache
_cached_weights: WeightsConfig | None = None


class WeightsConfig(BaseModel):
    parashari: dict[str, Any]
    kp: dict[str, Any]
    scoring: dict[str, Any]


def _find_weights_file() -> Path:
    """Walk up from this file's location to find config/weights.yaml.
    On AWS Lambda, LAMBDA_TASK_ROOT (/var/task) is checked first because
    site-packages and the task root are in separate directory trees.
    """
    # AWS Lambda: config is copied to $LAMBDA_TASK_ROOT/config/ by the Dockerfile
    lambda_root = os.environ.get("LAMBDA_TASK_ROOT")
    if lambda_root:
        candidate = Path(lambda_root) / "config" / "weights.yaml"
        if candidate.exists():
            return candidate

    # Local / dev: walk up from this file until we find config/weights.yaml
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "config" / "weights.yaml"
        if candidate.exists():
            return candidate

    raise FileNotFoundError(
        "Could not find config/weights.yaml by walking up from "
        f"{__file__}. Provide an explicit config_path."
    )


def load_weights(config_path: Path | str | None = None) -> WeightsConfig:
    """Load and validate weights.yaml. Searches upward from package root if path not given."""
    global _cached_weights

    if _cached_weights is not None:
        return _cached_weights

    resolved = _resolve_path(config_path)
    _cached_weights = _load_from_path(resolved)
    return _cached_weights


def reload_weights(config_path: Path | str | None = None) -> WeightsConfig:
    """Hot-reload weights without server restart."""
    global _cached_weights

    resolved = _resolve_path(config_path)
    _cached_weights = _load_from_path(resolved)
    return _cached_weights


def _resolve_path(config_path: Path | str | None) -> Path:
    if config_path is not None:
        return Path(config_path)
    return _find_weights_file()


def _load_from_path(path: Path) -> WeightsConfig:
    with path.open("r") as fh:
        raw = yaml.safe_load(fh)
    if not isinstance(raw, dict):
        raise ValueError(f"weights.yaml must be a YAML mapping, got {type(raw)}")
    return WeightsConfig.model_validate(raw)
