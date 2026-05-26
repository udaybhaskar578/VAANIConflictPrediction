from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from ephemeris.models import HouseCusp, PlanetPosition


class KPChart(BaseModel):
    chart_id: str
    name: str
    birth_time_provided: bool
    house_cusps: list[HouseCusp]
    planets: dict[str, PlanetPosition]
    # house number (1-12) -> sublord planet name
    cusp_sublords: dict[int, str]


class SublordChain(BaseModel):
    longitude: float
    sign_lord: str
    star_lord: str
    sub_lord: str
    sub_sub_lord: Optional[str] = None


class Significator(BaseModel):
    planet: str
    houses_signified: list[int]
    # {house_number: [reason_string, ...]}
    signification_reasons: dict[int, list[str]]
