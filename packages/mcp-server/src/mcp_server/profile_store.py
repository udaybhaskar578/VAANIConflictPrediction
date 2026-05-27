"""Persistent storage for birth profiles — survives across server sessions.

Local dev: JSON file at config/profiles.json
Lambda:    DynamoDB table (detected via AWS_LAMBDA_FUNCTION_NAME env var)
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

_PROFILE_FILE = Path(__file__).resolve().parents[4] / "config" / "profiles.json"
_DYNAMODB_TABLE = os.environ.get("PROFILES_TABLE", "vaani-profiles")
_ON_LAMBDA = bool(os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))


class ProfileNotFoundError(Exception):
    pass


class ProfileStore:
    def __init__(self, path: Path = _PROFILE_FILE) -> None:
        self._use_dynamodb = _ON_LAMBDA
        if self._use_dynamodb:
            import boto3
            self._table = boto3.resource("dynamodb").Table(_DYNAMODB_TABLE)
        else:
            self._path = path
            self._profiles: dict[str, dict[str, Any]] = self._load()

    # ------------------------------------------------------------------
    # Public interface (same regardless of backend)
    # ------------------------------------------------------------------

    def save(self, profile_name: str, profile: dict[str, Any]) -> None:
        key = profile_name.strip().lower()
        if self._use_dynamodb:
            self._table.put_item(Item={"profile_name": key, **profile})
        else:
            self._profiles[key] = profile
            self._persist()

    def load(self, profile_name: str) -> dict[str, Any]:
        key = profile_name.strip().lower()
        if self._use_dynamodb:
            response = self._table.get_item(Key={"profile_name": key})
            item = response.get("Item")
            if item is None:
                raise ProfileNotFoundError(
                    f"Profile '{profile_name}' not found. "
                    "Call save_profile first, or provide birth details directly."
                )
            item.pop("profile_name", None)
            return dict(item)
        else:
            try:
                return self._profiles[key]
            except KeyError:
                raise ProfileNotFoundError(
                    f"Profile '{profile_name}' not found. "
                    "Call save_profile first, or provide birth details directly."
                )

    def list_profiles(self) -> list[str]:
        if self._use_dynamodb:
            response = self._table.scan(ProjectionExpression="profile_name")
            return sorted(item["profile_name"] for item in response.get("Items", []))
        return sorted(self._profiles.keys())

    # ------------------------------------------------------------------
    # JSON backend helpers
    # ------------------------------------------------------------------

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            if self._path.exists():
                return json.loads(self._path.read_text())
        except Exception as exc:
            log.debug("Profile store load failed: %s", exc)
        return {}

    def _persist(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(self._profiles, indent=2))
        except Exception as exc:
            log.debug("Profile store save failed: %s", exc)
