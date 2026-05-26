from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime
from typing import Generator

import swisseph as swe

from ephemeris.ayanamsa import get_ayanamsa
from ephemeris.models import (
    AyanamsaMode,
    HouseCusp,
    PlanetPosition,
    longitude_to_nakshatra,
    longitude_to_sign_degree,
)

_swe_lock = threading.Lock()

PLANET_CONSTANTS: dict[str, int] = {
    "Sun": swe.SUN,
    "Moon": swe.MOON,
    "Mars": swe.MARS,
    "Mercury": swe.MERCURY,
    "Jupiter": swe.JUPITER,
    "Venus": swe.VENUS,
    "Saturn": swe.SATURN,
    "Rahu": swe.MEAN_NODE,
}

# House system bytes for swe.houses_ex
_HOUSE_SYSTEM_BYTES: dict[str, bytes] = {
    "W": b"W",  # whole sign
    "P": b"P",  # Placidus
}


@contextmanager
def SiderealMode(mode: AyanamsaMode) -> Generator[None, None, None]:
    sid_mode = get_ayanamsa(mode)
    with _swe_lock:
        swe.set_sid_mode(sid_mode)
        try:
            yield
        finally:
            # Reset to tropical after every sidereal block so callers never
            # inherit a stale sidereal mode from a previous thread.
            swe.set_sid_mode(swe.SIDM_FAGAN_BRADLEY)


class SwissEphWrapper:
    def compute_planet_positions(
        self, jd: float, mode: AyanamsaMode
    ) -> list[PlanetPosition]:
        positions: list[PlanetPosition] = []

        with SiderealMode(mode):
            for planet_name, planet_const in PLANET_CONSTANTS.items():
                result, _ = swe.calc_ut(
                    jd, planet_const, swe.FLG_SIDEREAL | swe.FLG_SPEED
                )
                lon = result[0] % 360.0
                speed = result[3]
                retrograde = speed < 0.0

                sign, deg_in_sign = longitude_to_sign_degree(lon)
                nakshatra, pada = longitude_to_nakshatra(lon)

                positions.append(
                    PlanetPosition(
                        planet=planet_name,
                        longitude=lon,
                        sign=sign,
                        degree_in_sign=deg_in_sign,
                        nakshatra=nakshatra,
                        nakshatra_pada=pada,
                        retrograde=retrograde,
                        speed=speed,
                    )
                )

            # Ketu is always exactly opposite Rahu
            rahu_pos = next(p for p in positions if p.planet == "Rahu")
            ketu_lon = (rahu_pos.longitude + 180.0) % 360.0
            ketu_sign, ketu_deg = longitude_to_sign_degree(ketu_lon)
            ketu_nak, ketu_pada = longitude_to_nakshatra(ketu_lon)

            positions.append(
                PlanetPosition(
                    planet="Ketu",
                    longitude=ketu_lon,
                    sign=ketu_sign,
                    degree_in_sign=ketu_deg,
                    nakshatra=ketu_nak,
                    nakshatra_pada=ketu_pada,
                    # Ketu always moves with Rahu (mean node is always retrograde)
                    retrograde=rahu_pos.retrograde,
                    speed=rahu_pos.speed,
                )
            )

        return positions

    def compute_house_cusps(
        self,
        jd: float,
        lat: float,
        lon: float,
        mode: AyanamsaMode,
        system: str = "W",
    ) -> list[HouseCusp]:
        house_system_byte = _HOUSE_SYSTEM_BYTES.get(system)
        if house_system_byte is None:
            raise ValueError(
                f"Unsupported house system '{system}'. Use 'W' (whole sign) or 'P' (Placidus)."
            )

        with SiderealMode(mode):
            cusps, ascmc = swe.houses_ex(
                jd, lat, lon, house_system_byte, swe.FLG_SIDEREAL
            )

        house_cusps: list[HouseCusp] = []
        for i in range(12):
            cusp_lon = cusps[i] % 360.0
            sign, deg_in_sign = longitude_to_sign_degree(cusp_lon)
            house_cusps.append(
                HouseCusp(
                    house=i + 1,
                    longitude=cusp_lon,
                    sign=sign,
                    degree_in_sign=deg_in_sign,
                )
            )

        return house_cusps

    @staticmethod
    def date_to_jd(dt: datetime) -> float:
        # swe.julday expects UT; callers are responsible for providing UTC datetime
        return swe.julday(
            dt.year,
            dt.month,
            dt.day,
            dt.hour + dt.minute / 60.0 + dt.second / 3600.0,
        )

    def get_ayanamsa_value(self, jd: float, mode: AyanamsaMode) -> float:
        with SiderealMode(mode):
            return swe.get_ayanamsa_ut(jd)
