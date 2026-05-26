from __future__ import annotations

from datetime import date, time
from enum import Enum
from typing import Optional

from pydantic import BaseModel, field_validator

SIGNS: list[str] = [
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
]

NAKSHATRAS: list[str] = [
    "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra",
    "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni", "Uttara Phalguni",
    "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha", "Jyeshtha",
    "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana", "Dhanishtha",
    "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada", "Revati",
]

# Each nakshatra spans 360/27 degrees
_NAKSHATRA_SPAN = 360.0 / 27.0
# Each pada is 1/4 of a nakshatra
_PADA_SPAN = _NAKSHATRA_SPAN / 4.0


def longitude_to_sign_degree(lon: float) -> tuple[str, float]:
    lon = lon % 360.0
    sign_index = int(lon // 30)
    degree_in_sign = lon % 30.0
    return SIGNS[sign_index], degree_in_sign


def longitude_to_nakshatra(lon: float) -> tuple[str, int]:
    lon = lon % 360.0
    nak_index = int(lon // _NAKSHATRA_SPAN)
    remainder = lon % _NAKSHATRA_SPAN
    pada = int(remainder // _PADA_SPAN) + 1
    # pada can be 5 only at exact boundary — clamp to 4
    pada = min(pada, 4)
    return NAKSHATRAS[nak_index], pada


class AyanamsaMode(str, Enum):
    LAHIRI = "lahiri"
    KP = "kp"
    RAMAN = "raman"
    YUKTESHWAR = "yukteshwar"


class ChartInput(BaseModel):
    name: str
    dob: date
    birth_time: Optional[time] = None
    birth_location: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    @field_validator("latitude")
    @classmethod
    def validate_latitude(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-90.0 <= v <= 90.0):
            raise ValueError(f"latitude must be between -90 and 90, got {v}")
        return v

    @field_validator("longitude")
    @classmethod
    def validate_longitude(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-180.0 <= v <= 180.0):
            raise ValueError(f"longitude must be between -180 and 180, got {v}")
        return v


class PlanetPosition(BaseModel):
    planet: str
    longitude: float
    sign: str
    degree_in_sign: float
    nakshatra: str
    nakshatra_pada: int
    retrograde: bool
    speed: float

    @field_validator("longitude")
    @classmethod
    def validate_longitude(cls, v: float) -> float:
        return v % 360.0

    @field_validator("nakshatra_pada")
    @classmethod
    def validate_pada(cls, v: int) -> int:
        if not (1 <= v <= 4):
            raise ValueError(f"nakshatra_pada must be 1-4, got {v}")
        return v


class HouseCusp(BaseModel):
    house: int
    longitude: float
    sign: str
    degree_in_sign: float

    @field_validator("house")
    @classmethod
    def validate_house(cls, v: int) -> int:
        if not (1 <= v <= 12):
            raise ValueError(f"house must be 1-12, got {v}")
        return v

    @field_validator("longitude")
    @classmethod
    def validate_longitude(cls, v: float) -> float:
        return v % 360.0
