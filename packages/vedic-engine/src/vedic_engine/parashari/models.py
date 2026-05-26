from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel

from ephemeris.models import HouseCusp, PlanetPosition

SIGN_LORDS: dict[str, str] = {
    "Aries": "Mars",
    "Taurus": "Venus",
    "Gemini": "Mercury",
    "Cancer": "Moon",
    "Leo": "Sun",
    "Virgo": "Mercury",
    "Libra": "Venus",
    "Scorpio": "Mars",
    "Sagittarius": "Jupiter",
    "Capricorn": "Saturn",
    "Aquarius": "Saturn",
    "Pisces": "Jupiter",
}

NATURAL_MALEFICS: set[str] = {"Saturn", "Mars", "Rahu", "Ketu", "Sun"}


class NatalChart(BaseModel):
    chart_id: str
    name: str
    dob: date
    birth_time_provided: bool
    latitude: float
    longitude: float
    planets: dict[str, PlanetPosition]
    houses: list[HouseCusp]
    ascendant_sign: Optional[str]
    moon_sign: str
    sun_sign: str
    sign_to_house: dict[str, int]
    planet_to_house: dict[str, int]
    house_to_sign: dict[int, str]
    house_lord: dict[int, str]


class DashaPeriod(BaseModel):
    dasha_lord: str
    antardasha_lord: str
    start: date
    end: date
    conflict_tendency: str
    notes: str


class TransitHit(BaseModel):
    date: date
    transiting_planet: str
    natal_point: str
    transit_house: int
    aspect_type: str
    ashtakavarga_bindus: int
    stress_score: float
    note: str
