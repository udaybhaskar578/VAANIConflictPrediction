"""Tool: compute_chart — geocode, compute natal chart, store in cache."""
from __future__ import annotations

import time
from datetime import date, datetime, time as dt_time
from types import SimpleNamespace
from typing import Any, Optional

from pydantic import BaseModel, field_validator

from ephemeris.geocoder import Geocoder, GeocodingError
from ephemeris.models import AyanamsaMode, HouseCusp, SIGNS
from ephemeris.swisseph_wrapper import SwissEphWrapper
from vedic_engine.kp.placidus import PlacidusCalculator
from vedic_engine.parashari.dasha import VimshottariDasha
from vedic_engine.parashari.models import NatalChart, SIGN_LORDS

from mcp_server.cache import ChartCache, ChartNotFoundError
from mcp_server.session import make_chart_id


class ComputeChartInput(BaseModel):
    name: str
    dob: str  # YYYY-MM-DD
    birth_time: Optional[str] = None  # HH:MM or None
    birth_location: str

    @field_validator("dob")
    @classmethod
    def validate_dob(cls, v: str) -> str:
        date.fromisoformat(v)  # raises ValueError if invalid
        return v

    @field_validator("birth_time")
    @classmethod
    def validate_birth_time(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v.strip():
            # Accept HH:MM or HH:MM:SS
            parts = v.strip().split(":")
            if len(parts) < 2:
                raise ValueError(f"birth_time must be HH:MM, got '{v}'")
            int(parts[0])
            int(parts[1])
        return v


def _build_whole_sign_houses(
    anchor_sign: str, planets: dict[str, Any]
) -> list[HouseCusp]:
    """Build 12 whole-sign house cusps anchored at anchor_sign (house 1)."""
    anchor_idx = SIGNS.index(anchor_sign)
    cusps: list[HouseCusp] = []
    for i in range(12):
        sign = SIGNS[(anchor_idx + i) % 12]
        cusp_lon = ((anchor_idx + i) % 12) * 30.0
        cusps.append(
            HouseCusp(
                house=i + 1,
                longitude=cusp_lon,
                sign=sign,
                degree_in_sign=0.0,
            )
        )
    return cusps


def _build_house_mappings(
    houses: list[HouseCusp],
    planets: dict[str, Any],
) -> tuple[dict[str, int], dict[int, str], dict[str, int], dict[int, str]]:
    """Return (sign_to_house, house_to_sign, planet_to_house, house_lord)."""
    sign_to_house: dict[str, int] = {}
    house_to_sign: dict[int, str] = {}
    for cusp in houses:
        sign_to_house[cusp.sign] = cusp.house
        house_to_sign[cusp.house] = cusp.sign

    planet_to_house: dict[str, int] = {}
    for planet_name, pos in planets.items():
        h = sign_to_house.get(pos.sign)
        if h is not None:
            planet_to_house[planet_name] = h

    house_lord: dict[int, str] = {}
    for h, sign in house_to_sign.items():
        house_lord[h] = SIGN_LORDS[sign]

    return sign_to_house, house_to_sign, planet_to_house, house_lord


def _build_natal_chart(
    chart_id: str,
    name: str,
    dob: date,
    birth_time_obj: Optional[dt_time],
    lat: float,
    lon: float,
    wrapper: SwissEphWrapper,
) -> NatalChart:
    """Compute and return a NatalChart for Parashari (Lahiri ayanamsa)."""
    if birth_time_obj is not None:
        dt = datetime(
            dob.year, dob.month, dob.day,
            birth_time_obj.hour, birth_time_obj.minute, 0
        )
    else:
        dt = datetime(dob.year, dob.month, dob.day, 12, 0, 0)

    jd = wrapper.date_to_jd(dt)
    planet_positions = wrapper.compute_planet_positions(jd, AyanamsaMode.LAHIRI)
    planets_dict = {p.planet: p for p in planet_positions}

    moon = planets_dict["Moon"]
    sun = planets_dict["Sun"]
    moon_sign = moon.sign
    sun_sign = sun.sign

    if birth_time_obj is not None:
        # Ascendant-based whole-sign houses
        house_cusps = wrapper.compute_house_cusps(jd, lat, lon, AyanamsaMode.LAHIRI, system="W")
        ascendant_sign: Optional[str] = house_cusps[0].sign if house_cusps else moon_sign
    else:
        # Moon-sign whole-sign houses
        house_cusps = _build_whole_sign_houses(moon_sign, planets_dict)
        ascendant_sign = None

    sign_to_house, house_to_sign, planet_to_house, house_lord = _build_house_mappings(
        house_cusps, planets_dict
    )

    return NatalChart(
        chart_id=chart_id,
        name=name,
        dob=dob,
        birth_time_provided=birth_time_obj is not None,
        latitude=lat,
        longitude=lon,
        planets=planets_dict,
        houses=house_cusps,
        ascendant_sign=ascendant_sign,
        moon_sign=moon_sign,
        sun_sign=sun_sign,
        sign_to_house=sign_to_house,
        planet_to_house=planet_to_house,
        house_to_sign=house_to_sign,
        house_lord=house_lord,
    )


def _get_current_dasha(
    natal_chart: NatalChart,
) -> tuple[str, str]:
    """Return (current_dasha_lord, current_antardasha_lord) as of today."""
    today = date.today()
    moon_pos = natal_chart.planets.get("Moon")
    if moon_pos is None:
        return "Unknown", "Unknown"

    dasha = VimshottariDasha()
    periods = dasha.get_dasha_periods(moon_pos, natal_chart.dob, today, today)
    if periods:
        p = periods[0]
        return p.dasha_lord, p.antardasha_lord
    return "Unknown", "Unknown"


async def handle_compute_chart(
    name: str,
    dob: str,
    birth_time: Optional[str],
    birth_location: str,
    cache: ChartCache,
    geocoder: Geocoder,
    wrapper: SwissEphWrapper,
) -> dict[str, Any]:
    """MCP tool handler for compute_chart."""
    try:
        inp = ComputeChartInput(
            name=name,
            dob=dob,
            birth_time=birth_time,
            birth_location=birth_location,
        )
    except Exception as exc:
        return {"error": f"Invalid input: {exc}"}

    chart_id = make_chart_id(name, dob, birth_time, birth_location)

    # Return cached result if available (TTL still valid).
    try:
        entry = cache.get(chart_id)
        natal: NatalChart = entry["parashari"]
        dasha_lord, antardasha_lord = _get_current_dasha(natal)
        return _build_response(chart_id, natal, dasha_lord, antardasha_lord, entry["computed_at"])
    except ChartNotFoundError:
        pass  # Not cached or expired — recompute below.

    # Geocode
    try:
        lat, lon = geocoder.geocode(inp.birth_location)
    except GeocodingError as exc:
        return {"error": str(exc), "chart_id": chart_id}

    # Parse dob and birth_time
    dob_date = date.fromisoformat(inp.dob)
    birth_time_obj: Optional[dt_time] = None
    birth_time_str = (inp.birth_time or "").strip()
    if birth_time_str:
        parts = birth_time_str.split(":")
        birth_time_obj = dt_time(int(parts[0]), int(parts[1]))

    # Compute Parashari natal chart
    natal_chart = _build_natal_chart(
        chart_id=chart_id,
        name=inp.name,
        dob=dob_date,
        birth_time_obj=birth_time_obj,
        lat=lat,
        lon=lon,
        wrapper=wrapper,
    )

    # Compute KP chart (only if birth_time provided)
    kp_chart = None
    if birth_time_obj is not None:
        try:
            dt = datetime(
                dob_date.year, dob_date.month, dob_date.day,
                birth_time_obj.hour, birth_time_obj.minute, 0
            )
            jd = wrapper.date_to_jd(dt)
            ns = SimpleNamespace(chart_id=chart_id, name=inp.name)
            placidus = PlacidusCalculator()
            kp_chart = placidus.compute_kp_chart(
                natal_input=ns,
                jd=jd,
                lat=lat,
                lon=lon,
                wrapper=wrapper,
                birth_time_provided=True,
            )
        except Exception:
            # KP failure is non-fatal; proceed with Parashari only.
            kp_chart = None

    computed_at = time.time()
    cache.set(
        chart_id,
        {
            "parashari": natal_chart,
            "kp": kp_chart,
            "input": inp,
            "computed_at": computed_at,
        },
    )

    dasha_lord, antardasha_lord = _get_current_dasha(natal_chart)
    return _build_response(chart_id, natal_chart, dasha_lord, antardasha_lord, computed_at)


def _build_response(
    chart_id: str,
    natal: NatalChart,
    dasha_lord: str,
    antardasha_lord: str,
    computed_at: float,
) -> dict[str, Any]:
    from datetime import timezone
    computed_at_iso = datetime.fromtimestamp(computed_at, tz=timezone.utc).isoformat()
    return {
        "chart_id": chart_id,
        "name": natal.name,
        "ascendant": natal.ascendant_sign,
        "moon_sign": natal.moon_sign,
        "sun_sign": natal.sun_sign,
        "current_dasha_lord": dasha_lord,
        "current_antardasha_lord": antardasha_lord,
        "system": "parashari+kp",
        "computed_at": computed_at_iso,
        "birth_time_provided": natal.birth_time_provided,
    }
