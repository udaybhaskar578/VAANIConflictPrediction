from __future__ import annotations

from vedic_engine.kp.models import KPChart, Significator
from vedic_engine.kp.sublord_chain import KPSublordChain
from vedic_engine.parashari.models import NatalChart

# Houses relevant to conflict analysis per spec.
_CONFLICT_HOUSES: list[int] = [2, 6, 7, 8, 11, 12]


class KPSignificatorBuilder:
    def build(self, kp_chart: KPChart, natal_chart: NatalChart) -> list[Significator]:
        all_planets = list(kp_chart.planets.keys())

        # Pre-build star_lord lookup: planet name -> star lord of that planet's longitude.
        planet_star_lord: dict[str, str] = {}
        for planet_name, pos in kp_chart.planets.items():
            chain = KPSublordChain.get_sublord_chain(pos.longitude)
            planet_star_lord[planet_name] = chain.star_lord

        # For each house in focus, collect:
        #   occupants: planets physically in that house
        occupants: dict[int, list[str]] = {h: [] for h in _CONFLICT_HOUSES}
        for planet_name, house_num in natal_chart.planet_to_house.items():
            if house_num in _CONFLICT_HOUSES:
                occupants[house_num].append(planet_name)

        significators: list[Significator] = []

        for planet in all_planets:
            houses_signified: dict[int, list[str]] = {}

            for house in _CONFLICT_HOUSES:
                reasons: list[str] = []
                house_lord = natal_chart.house_lord.get(house)

                # Level 1: planet's star lord is an occupant of this house.
                star_lord_of_planet = planet_star_lord.get(planet)
                if star_lord_of_planet and star_lord_of_planet in occupants[house]:
                    reasons.append("star_lord_of_occupant")

                # Level 2: planet itself occupies this house.
                if natal_chart.planet_to_house.get(planet) == house:
                    reasons.append("occupant")

                # Level 3: planet's star lord is the house lord.
                if house_lord and star_lord_of_planet == house_lord:
                    reasons.append("star_lord_of_house_lord")

                # Level 4: planet is the house lord.
                if house_lord and planet == house_lord:
                    reasons.append("house_lord")

                if reasons:
                    houses_signified[house] = reasons

            if houses_signified:
                significators.append(
                    Significator(
                        planet=planet,
                        houses_signified=sorted(houses_signified.keys()),
                        signification_reasons=houses_signified,
                    )
                )

        return significators

    def get_conflict_significators(
        self,
        significators: list[Significator],
        conflict_houses: list[int],
    ) -> list[str]:
        conflict_set = set(conflict_houses)
        return [
            s.planet
            for s in significators
            if conflict_set.intersection(s.houses_signified)
        ]
