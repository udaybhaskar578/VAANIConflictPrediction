"""Tools: save_profile, load_profile — persistent birth profile management."""
from __future__ import annotations

from datetime import date
from datetime import time as dt_time
from typing import Any, Optional

from pydantic import BaseModel, field_validator

from ephemeris.geocoder import Geocoder
from ephemeris.swisseph_wrapper import SwissEphWrapper

from mcp_server.cache import ChartCache
from mcp_server.profile_store import ProfileStore, ProfileNotFoundError
from mcp_server.tools.compute_chart import handle_compute_chart


class SaveProfileInput(BaseModel):
    profile_name: str
    name: str
    dob: str  # YYYY-MM-DD
    birth_location: str
    birth_time: Optional[str] = None  # HH:MM or None

    @field_validator("dob")
    @classmethod
    def validate_dob(cls, v: str) -> str:
        date.fromisoformat(v)
        return v

    @field_validator("birth_time")
    @classmethod
    def validate_birth_time(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v.strip():
            parts = v.strip().split(":")
            if len(parts) < 2:
                raise ValueError(f"birth_time must be HH:MM, got '{v}'")
            hour, minute = int(parts[0]), int(parts[1])
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError(f"birth_time hour/minute out of range: '{v}'")
        return v


async def handle_save_profile(
    profile_name: str,
    name: str,
    dob: str,
    birth_location: str,
    birth_time: Optional[str],
    store: ProfileStore,
) -> dict[str, Any]:
    """Validate and persist a birth profile under a short memorable name."""
    try:
        inp = SaveProfileInput(
            profile_name=profile_name,
            name=name,
            dob=dob,
            birth_location=birth_location,
            birth_time=birth_time,
        )
    except Exception as exc:
        return {"error": f"Invalid input: {exc}"}

    profile: dict[str, Any] = {
        "name": inp.name,
        "dob": inp.dob,
        "birth_location": inp.birth_location,
        "birth_time": inp.birth_time,
    }
    store.save(inp.profile_name, profile)

    return {
        "saved": True,
        "profile_name": inp.profile_name.strip().lower(),
        "name": inp.name,
        "dob": inp.dob,
        "birth_location": inp.birth_location,
        "birth_time": inp.birth_time,
    }


async def handle_load_profile(
    profile_name: str,
    store: ProfileStore,
    cache: ChartCache,
    geocoder: Geocoder,
    wrapper: SwissEphWrapper,
) -> dict[str, Any]:
    """Load a saved profile and compute (or retrieve cached) natal chart in one step."""
    try:
        profile = store.load(profile_name)
    except ProfileNotFoundError as exc:
        available = store.list_profiles()
        return {
            "error": str(exc),
            "available_profiles": available,
        }

    result = await handle_compute_chart(
        name=profile["name"],
        dob=profile["dob"],
        birth_time=profile.get("birth_time"),
        birth_location=profile["birth_location"],
        cache=cache,
        geocoder=geocoder,
        wrapper=wrapper,
    )

    if "error" not in result:
        result["profile_name"] = profile_name.strip().lower()

    return result
