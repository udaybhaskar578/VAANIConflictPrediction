from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional

from ephemeris.models import AyanamsaMode, SIGNS
from ephemeris.swisseph_wrapper import SwissEphWrapper

from vedic_engine.parashari.models import NatalChart, TransitHit

# Default stress scores per signal key — mirrors weights.yaml for standalone use.
_DEFAULT_WEIGHTS: dict[str, float] = {
    "saturn_conjunct_natal_moon": 22,
    "saturn_12th_from_natal_moon": 14,
    "saturn_1st_from_natal_moon": 18,
    "saturn_2nd_from_natal_moon": 12,
    "saturn_8th_from_natal_moon": 16,
    "saturn_conjunct_natal_venus": 16,
    "saturn_conjunct_natal_ascendant": 13,
    "saturn_transiting_7th_house": 15,
    "mars_conjunct_natal_moon": 20,
    "mars_8th_from_natal_moon": 14,
    "mars_conjunct_natal_venus": 15,
    "mars_transiting_7th_house": 17,
    "mars_conjunct_natal_ascendant": 12,
    "rahu_conjunct_natal_moon": 18,
    "rahu_conjunct_natal_ascendant": 14,
    "rahu_transiting_7th_house": 16,
    "rahu_conjunct_natal_venus": 14,
    "ketu_conjunct_natal_moon": 15,
    "ketu_transiting_7th_house": 13,
    "ketu_conjunct_natal_venus": 12,
    "sun_conjunct_natal_moon": 10,
    "sun_transiting_7th_house": 8,
    # Special Parashari aspects hitting natal Moon
    "mars_special_aspect_natal_moon": 16,
    "saturn_special_aspect_natal_moon": 14,
}

# Orb for conjunction checks in degrees
_CONJUNCTION_ORB: float = 2.0

# How many houses away each planet gets special aspects (beyond universal 7th).
# Values are additional houses FROM the planet's sign (1-based, whole sign).
_SPECIAL_ASPECTS: dict[str, list[int]] = {
    "Mars": [4, 8],
    "Jupiter": [5, 9],
    "Saturn": [3, 10],
}


class TransitAnalyzer:
    def __init__(self, weights: Optional[dict] = None) -> None:
        self._w: dict[str, float] = {**_DEFAULT_WEIGHTS, **(weights or {})}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_transit_hits(
        self,
        natal_chart: NatalChart,
        start_date: date,
        end_date: date,
        wrapper: SwissEphWrapper,
    ) -> list[TransitHit]:
        hits: list[TransitHit] = []
        current = start_date
        while current <= end_date:
            jd = wrapper.date_to_jd(
                datetime(current.year, current.month, current.day, 12, 0, 0, tzinfo=timezone.utc)
            )
            daily_positions = wrapper.compute_planet_positions(jd, AyanamsaMode.LAHIRI)
            transit_map = {p.planet: p for p in daily_positions}

            hits.extend(self._check_saturn(current, transit_map, natal_chart))
            hits.extend(self._check_mars(current, transit_map, natal_chart))
            hits.extend(self._check_rahu(current, transit_map, natal_chart))
            hits.extend(self._check_ketu(current, transit_map, natal_chart))
            hits.extend(self._check_sun(current, transit_map, natal_chart))
            hits.extend(self._check_special_aspects(current, transit_map, natal_chart))

            current += timedelta(days=1)
        return hits

    # ------------------------------------------------------------------
    # Per-planet checkers
    # ------------------------------------------------------------------

    def _check_saturn(self, day: date, tm: dict, chart: NatalChart) -> list[TransitHit]:
        hits: list[TransitHit] = []
        sat = tm.get("Saturn")
        if sat is None:
            return hits

        moon = chart.planets.get("Moon")
        venus = chart.planets.get("Venus")

        if moon is not None:
            # Conjunction
            if self._angular_distance(sat.longitude, moon.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Saturn", "Moon", sat.longitude, chart,
                                           "conjunction", "saturn_conjunct_natal_moon",
                                           "Saturn conjunct natal Moon — Sade Sati peak or direct hit"))
            # Sign-based Sade Sati and Ashtama rules
            sat_sign = sat.sign
            moon_sign = chart.moon_sign
            houses_from_moon = self._sign_distance(moon_sign, sat_sign)
            if houses_from_moon == 12:
                hits.append(self._make_hit(day, "Saturn", "Moon", sat.longitude, chart,
                                           "sign_transit", "saturn_12th_from_natal_moon",
                                           "Saturn in 12th sign from natal Moon — Sade Sati start"))
            elif houses_from_moon == 1:
                hits.append(self._make_hit(day, "Saturn", "Moon", sat.longitude, chart,
                                           "sign_transit", "saturn_1st_from_natal_moon",
                                           "Saturn in 1st sign from natal Moon — Sade Sati peak"))
            elif houses_from_moon == 2:
                hits.append(self._make_hit(day, "Saturn", "Moon", sat.longitude, chart,
                                           "sign_transit", "saturn_2nd_from_natal_moon",
                                           "Saturn in 2nd sign from natal Moon — Sade Sati end"))
            elif houses_from_moon == 8:
                hits.append(self._make_hit(day, "Saturn", "Moon", sat.longitude, chart,
                                           "sign_transit", "saturn_8th_from_natal_moon",
                                           "Saturn in 8th sign from natal Moon — Ashtama Shani"))

        if venus is not None:
            if self._angular_distance(sat.longitude, venus.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Saturn", "Venus", sat.longitude, chart,
                                           "conjunction", "saturn_conjunct_natal_venus",
                                           "Saturn conjunct natal Venus — relationship restriction"))

        if chart.birth_time_provided:
            asc = chart.planets.get("Ascendant") or self._ascendant_pseudo_planet(chart)
            if asc is not None and self._angular_distance(sat.longitude, asc.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Saturn", "Ascendant", sat.longitude, chart,
                                           "conjunction", "saturn_conjunct_natal_ascendant",
                                           "Saturn conjunct natal Ascendant — identity-level pressure"))
            transit_house = self._planet_in_house(sat.longitude, chart)
            if transit_house == 7:
                hits.append(self._make_hit(day, "Saturn", "7th house", sat.longitude, chart,
                                           "house_transit", "saturn_transiting_7th_house",
                                           "Saturn transiting 7th house — direct partnership suppression"))

        return hits

    def _check_mars(self, day: date, tm: dict, chart: NatalChart) -> list[TransitHit]:
        hits: list[TransitHit] = []
        mars = tm.get("Mars")
        if mars is None:
            return hits

        moon = chart.planets.get("Moon")
        venus = chart.planets.get("Venus")

        if moon is not None:
            if self._angular_distance(mars.longitude, moon.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Mars", "Moon", mars.longitude, chart,
                                           "conjunction", "mars_conjunct_natal_moon",
                                           "Mars conjunct natal Moon — emotional volatility and reactive anger"))
            if self._sign_distance(chart.moon_sign, mars.sign) == 8:
                hits.append(self._make_hit(day, "Mars", "Moon", mars.longitude, chart,
                                           "sign_transit", "mars_8th_from_natal_moon",
                                           "Mars in 8th sign from natal Moon — sudden conflict shocks"))

        if venus is not None:
            if self._angular_distance(mars.longitude, venus.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Mars", "Venus", mars.longitude, chart,
                                           "conjunction", "mars_conjunct_natal_venus",
                                           "Mars conjunct natal Venus — desire frustration and jealousy"))

        if chart.birth_time_provided:
            asc = self._ascendant_pseudo_planet(chart)
            if asc is not None and self._angular_distance(mars.longitude, asc.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Mars", "Ascendant", mars.longitude, chart,
                                           "conjunction", "mars_conjunct_natal_ascendant",
                                           "Mars conjunct natal Ascendant — aggressive outward projection"))
            transit_house = self._planet_in_house(mars.longitude, chart)
            if transit_house == 7:
                hits.append(self._make_hit(day, "Mars", "7th house", mars.longitude, chart,
                                           "house_transit", "mars_transiting_7th_house",
                                           "Mars transiting 7th house — combative energy in partnership zone"))

        return hits

    def _check_rahu(self, day: date, tm: dict, chart: NatalChart) -> list[TransitHit]:
        hits: list[TransitHit] = []
        rahu = tm.get("Rahu")
        if rahu is None:
            return hits

        moon = chart.planets.get("Moon")
        venus = chart.planets.get("Venus")

        if moon is not None:
            if self._angular_distance(rahu.longitude, moon.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Rahu", "Moon", rahu.longitude, chart,
                                           "conjunction", "rahu_conjunct_natal_moon",
                                           "Rahu conjunct natal Moon — obsessive thinking and emotional confusion"))

        if venus is not None:
            if self._angular_distance(rahu.longitude, venus.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Rahu", "Venus", rahu.longitude, chart,
                                           "conjunction", "rahu_conjunct_natal_venus",
                                           "Rahu conjunct natal Venus — obsessive attachment and jealousy"))

        if chart.birth_time_provided:
            asc = self._ascendant_pseudo_planet(chart)
            if asc is not None and self._angular_distance(rahu.longitude, asc.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Rahu", "Ascendant", rahu.longitude, chart,
                                           "conjunction", "rahu_conjunct_natal_ascendant",
                                           "Rahu conjunct natal Ascendant — identity disturbance"))
            transit_house = self._planet_in_house(rahu.longitude, chart)
            if transit_house == 7:
                hits.append(self._make_hit(day, "Rahu", "7th house", rahu.longitude, chart,
                                           "house_transit", "rahu_transiting_7th_house",
                                           "Rahu transiting 7th house — foreign element in relationship"))

        return hits

    def _check_ketu(self, day: date, tm: dict, chart: NatalChart) -> list[TransitHit]:
        hits: list[TransitHit] = []
        ketu = tm.get("Ketu")
        if ketu is None:
            return hits

        moon = chart.planets.get("Moon")
        venus = chart.planets.get("Venus")

        if moon is not None:
            if self._angular_distance(ketu.longitude, moon.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Ketu", "Moon", ketu.longitude, chart,
                                           "conjunction", "ketu_conjunct_natal_moon",
                                           "Ketu conjunct natal Moon — detachment and emotional withdrawal"))

        if venus is not None:
            if self._angular_distance(ketu.longitude, venus.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Ketu", "Venus", ketu.longitude, chart,
                                           "conjunction", "ketu_conjunct_natal_venus",
                                           "Ketu conjunct natal Venus — renunciation energy in relationship"))

        if chart.birth_time_provided:
            transit_house = self._planet_in_house(ketu.longitude, chart)
            if transit_house == 7:
                hits.append(self._make_hit(day, "Ketu", "7th house", ketu.longitude, chart,
                                           "house_transit", "ketu_transiting_7th_house",
                                           "Ketu transiting 7th house — karmic detachment from partnership"))

        return hits

    def _check_sun(self, day: date, tm: dict, chart: NatalChart) -> list[TransitHit]:
        hits: list[TransitHit] = []
        sun = tm.get("Sun")
        if sun is None:
            return hits

        moon = chart.planets.get("Moon")
        if moon is not None:
            if self._angular_distance(sun.longitude, moon.longitude) <= _CONJUNCTION_ORB:
                hits.append(self._make_hit(day, "Sun", "Moon", sun.longitude, chart,
                                           "conjunction", "sun_conjunct_natal_moon",
                                           "Sun conjunct natal Moon — ego-emotion clash, New Moon pressure"))

        if chart.birth_time_provided:
            transit_house = self._planet_in_house(sun.longitude, chart)
            if transit_house == 7:
                hits.append(self._make_hit(day, "Sun", "7th house", sun.longitude, chart,
                                           "house_transit", "sun_transiting_7th_house",
                                           "Sun transiting 7th house — ego projection into partnership area"))

        return hits

    def _check_special_aspects(self, day: date, tm: dict, chart: NatalChart) -> list[TransitHit]:
        """Check Parashari special aspects from malefics to natal Moon."""
        hits: list[TransitHit] = []
        moon = chart.planets.get("Moon")
        if moon is None:
            return hits

        moon_sign_idx = SIGNS.index(chart.moon_sign)

        for planet_name, extra_houses in _SPECIAL_ASPECTS.items():
            planet = tm.get(planet_name)
            if planet is None:
                continue
            planet_sign_idx = SIGNS.index(planet.sign)
            for aspect_house in extra_houses:
                # Which sign does this special aspect land on?
                # Aspect from planet at sign index p falls on sign (p + aspect_house - 1) % 12
                aspected_sign_idx = (planet_sign_idx + aspect_house - 1) % 12
                if aspected_sign_idx == moon_sign_idx:
                    weight_key = f"{planet_name.lower()}_special_aspect_natal_moon"
                    score = self._w.get(weight_key, self._w.get("mars_special_aspect_natal_moon", 16)
                                        if planet_name == "Mars" else self._w.get("saturn_special_aspect_natal_moon", 14))
                    transit_house = self._planet_in_house(planet.longitude, chart)
                    hit = TransitHit(
                        date=day,
                        transiting_planet=planet_name,
                        natal_point="Moon",
                        transit_house=transit_house,
                        aspect_type="special",
                        ashtakavarga_bindus=0,
                        stress_score=score,
                        note=(
                            f"{planet_name} special aspect (house {aspect_house}) hits natal Moon "
                            f"in {chart.moon_sign}"
                        ),
                    )
                    hits.append(hit)

        return hits

    # ------------------------------------------------------------------
    # Helper: build a TransitHit with house and zero bindus (caller fills bindus later)
    # ------------------------------------------------------------------

    def _make_hit(
        self,
        day: date,
        transiting_planet: str,
        natal_point: str,
        transit_lon: float,
        chart: NatalChart,
        aspect_type: str,
        weight_key: str,
        note: str,
    ) -> TransitHit:
        transit_house = self._planet_in_house(transit_lon, chart)
        score = self._w.get(weight_key, 0.0)
        return TransitHit(
            date=day,
            transiting_planet=transiting_planet,
            natal_point=natal_point,
            transit_house=transit_house,
            aspect_type=aspect_type,
            ashtakavarga_bindus=0,
            stress_score=score,
            note=note,
        )

    # ------------------------------------------------------------------
    # Private geometry helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _angular_distance(lon1: float, lon2: float) -> float:
        """Shortest arc between two ecliptic longitudes (0–180)."""
        diff = abs(lon1 - lon2) % 360.0
        return diff if diff <= 180.0 else 360.0 - diff

    @staticmethod
    def _sign_from_house(natal_moon_sign: str, houses_away: int) -> str:
        """Sign N houses (1-based) away from natal_moon_sign in whole-sign order."""
        base_idx = SIGNS.index(natal_moon_sign)
        return SIGNS[(base_idx + houses_away - 1) % 12]

    @staticmethod
    def _sign_distance(from_sign: str, to_sign: str) -> int:
        """1-based whole-sign distance from from_sign to to_sign (1 = same sign, 7 = opposite)."""
        return (SIGNS.index(to_sign) - SIGNS.index(from_sign)) % 12 + 1

    def _planet_in_house(self, transit_lon: float, chart: NatalChart) -> int:
        """Return the natal house (1-12) a transit longitude falls in using whole-sign houses."""
        if not chart.birth_time_provided or not chart.ascendant_sign:
            # Without Ascendant, house 1 is natal Moon sign (whole sign from Moon)
            anchor_sign = chart.moon_sign
        else:
            anchor_sign = chart.ascendant_sign

        transit_sign_idx = int(transit_lon % 360.0 // 30)
        transit_sign = SIGNS[transit_sign_idx]
        anchor_idx = SIGNS.index(anchor_sign)
        transit_idx = SIGNS.index(transit_sign)
        return (transit_idx - anchor_idx) % 12 + 1

    def _ascendant_pseudo_planet(self, chart: NatalChart):
        """Return a minimal object with longitude for the natal Ascendant, or None."""
        if not chart.birth_time_provided or not chart.ascendant_sign:
            return None
        if chart.houses:
            house1 = next((h for h in chart.houses if h.house == 1), None)
            if house1 is not None:
                return house1
        return None
