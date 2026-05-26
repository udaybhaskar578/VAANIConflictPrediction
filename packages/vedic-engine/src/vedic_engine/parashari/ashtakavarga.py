from __future__ import annotations

from ephemeris.models import SIGNS
from vedic_engine.parashari.models import NatalChart

# Classical 7 planets used as Ashtakavarga contributors.
_CLASSICAL_PLANETS: list[str] = [
    "Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn"
]

# Contributor tables: for each planet being analyzed, maps contributor name
# to the list of houses (1-based, counted FROM the contributor's natal position)
# that yield a bindu for the planet under analysis.
#
# Source: Brihat Parasara Hora Shastra, Ashtakavarga chapters.
_BAV_TABLES: dict[str, dict[str, list[int]]] = {
    "Sun": {
        "Sun":       [1, 2, 4, 7, 8, 9, 10, 11],
        "Moon":      [3, 6, 10, 11],
        "Mars":      [1, 2, 4, 7, 8, 9, 10, 11],
        "Mercury":   [3, 5, 6, 9, 10, 11, 12],
        "Jupiter":   [5, 6, 9, 11],
        "Venus":     [6, 7, 12],
        "Saturn":    [1, 2, 4, 7, 8, 9, 10, 11],
        "Ascendant": [3, 4, 6, 10, 11, 12],
    },
    "Moon": {
        "Sun":       [3, 6, 7, 8, 10, 11],
        "Moon":      [1, 3, 6, 7, 10, 11],
        "Mars":      [2, 3, 5, 6, 9, 10, 11],
        "Mercury":   [1, 3, 4, 5, 7, 8, 10, 11],
        "Jupiter":   [1, 4, 7, 8, 10, 11, 12],
        "Venus":     [3, 4, 5, 7, 9, 10, 11],
        "Saturn":    [3, 5, 6, 11],
        "Ascendant": [3, 6, 10, 11],
    },
    "Mars": {
        "Sun":       [3, 5, 6, 10, 11],
        "Moon":      [3, 6, 11],
        "Mars":      [1, 2, 4, 7, 8, 10, 11],
        "Mercury":   [3, 5, 6, 11],
        "Jupiter":   [6, 10, 11, 12],
        "Venus":     [6, 8, 11, 12],
        "Saturn":    [1, 4, 7, 8, 9, 10, 11],
        "Ascendant": [1, 3, 6, 10, 11],
    },
    "Mercury": {
        "Sun":       [5, 6, 9, 11, 12],
        "Moon":      [2, 4, 6, 8, 10, 11],
        "Mars":      [1, 2, 4, 7, 8, 9, 10, 11],
        "Mercury":   [1, 3, 5, 6, 9, 10, 11, 12],
        "Jupiter":   [6, 8, 11, 12],
        "Venus":     [1, 2, 3, 4, 5, 8, 9, 11],
        "Saturn":    [1, 2, 4, 7, 8, 9, 10, 11],
        "Ascendant": [1, 2, 4, 6, 8, 10, 11],
    },
    "Jupiter": {
        "Sun":       [1, 2, 3, 4, 7, 8, 9, 10, 11],
        "Moon":      [2, 5, 7, 9, 11],
        "Mars":      [1, 2, 4, 7, 8, 10, 11],
        "Mercury":   [1, 2, 4, 5, 6, 9, 10, 11],
        "Jupiter":   [1, 2, 3, 4, 7, 8, 10, 11],
        "Venus":     [2, 5, 6, 9, 10, 11],
        "Saturn":    [3, 5, 6, 12],
        "Ascendant": [1, 2, 4, 5, 6, 7, 9, 10, 11],
    },
    "Venus": {
        "Sun":       [8, 11, 12],
        "Moon":      [1, 2, 3, 4, 5, 8, 9, 11, 12],
        "Mars":      [3, 4, 6, 9, 11, 12],
        "Mercury":   [3, 5, 6, 9, 11],
        "Jupiter":   [5, 8, 9, 10, 11],
        "Venus":     [1, 2, 3, 4, 5, 8, 9, 10, 11],
        "Saturn":    [3, 4, 5, 8, 9, 10, 11],
        "Ascendant": [1, 2, 3, 4, 5, 8, 9, 11],
    },
    "Saturn": {
        "Sun":       [1, 2, 4, 7, 8, 10, 11],
        "Moon":      [3, 6, 11],
        "Mars":      [3, 5, 6, 10, 11, 12],
        "Mercury":   [6, 8, 9, 10, 11, 12],
        "Jupiter":   [5, 6, 11, 12],
        "Venus":     [6, 11, 12],
        "Saturn":    [3, 5, 6, 11],
        "Ascendant": [1, 3, 4, 6, 10, 11],
    },
}


def _contributor_house(chart: NatalChart, contributor: str) -> int:
    """Return the natal house (1-based sign index) of a contributor."""
    if contributor == "Ascendant":
        if chart.ascendant_sign:
            return SIGNS.index(chart.ascendant_sign) + 1
        # If no Ascendant, use house 1 = Moon sign anchor; Ascendant = 1
        return SIGNS.index(chart.moon_sign) + 1

    planet = chart.planets.get(contributor)
    if planet is None:
        # Rahu/Ketu or non-classical planets not expected here; safe fallback
        return 1
    return SIGNS.index(planet.sign) + 1


def _house_offset(contributor_house: int, transit_house_sign_idx: int) -> int:
    """
    Return 1-based house count FROM contributor's sign TO the transit sign.
    E.g. contributor in sign 1 (Aries), transit in sign 7 (Libra) → house 7.
    """
    # Both are 1-based sign numbers (1=Aries … 12=Pisces)
    return (transit_house_sign_idx - contributor_house) % 12 + 1


class AshtakavargaCalculator:
    def compute_bav(self, natal_chart: NatalChart, planet: str) -> list[int]:
        """
        Return the Bhinnashtakavarga for `planet`: 12 bindu counts, one per house.
        Index 0 = house 1, index 11 = house 12.
        """
        if planet not in _BAV_TABLES:
            raise ValueError(f"No BAV table for planet '{planet}'. Use one of {list(_BAV_TABLES)}")

        contributor_table = _BAV_TABLES[planet]
        bindus = [0] * 12

        for house_idx in range(12):
            # house_idx 0 = sign Aries (sign number 1), etc.
            transit_sign_number = house_idx + 1  # 1-based

            for contributor, benefic_houses in contributor_table.items():
                c_house = _contributor_house(natal_chart, contributor)
                offset = _house_offset(c_house, transit_sign_number)
                if offset in benefic_houses:
                    bindus[house_idx] += 1

        return bindus

    def compute_sav(self, natal_chart: NatalChart) -> list[int]:
        """
        Return Sarvashtakavarga: sum of BAV across all 7 classical planets.
        12-element list (index 0 = house 1).
        """
        sav = [0] * 12
        for planet in _CLASSICAL_PLANETS:
            bav = self.compute_bav(natal_chart, planet)
            for i in range(12):
                sav[i] += bav[i]
        return sav

    def get_bindus_for_transit(
        self,
        natal_chart: NatalChart,
        transiting_planet: str,
        transit_house: int,
    ) -> tuple[int, int]:
        """
        Return (bav_bindus, sav_total) for `transiting_planet` in `transit_house` (1-based).

        bav_bindus: bindus in that house from the planet's own BAV table.
        sav_total:  total SAV bindus across all planets for that house.
        """
        if transit_house < 1 or transit_house > 12:
            raise ValueError(f"transit_house must be 1-12, got {transit_house}")

        house_idx = transit_house - 1

        if transiting_planet in _BAV_TABLES:
            bav = self.compute_bav(natal_chart, transiting_planet)
            bav_bindus = bav[house_idx]
        else:
            # Rahu and Ketu have no BAV table — return 0 for BAV bindus
            bav_bindus = 0

        sav = self.compute_sav(natal_chart)
        sav_total = sav[house_idx]

        return bav_bindus, sav_total
