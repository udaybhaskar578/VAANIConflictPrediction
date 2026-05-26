from __future__ import annotations

from pydantic import BaseModel, field_validator

from vedic_engine.parashari.models import NatalChart

MALEFICS: tuple[str, ...] = ("Mars", "Saturn", "Rahu", "Ketu", "Sun")

DEFAULT_SCORES: dict[tuple[str, str, str], float] = {
    ("Mars", "Moon", "opposition"): 24,
    ("Mars", "Moon", "square"): 20,
    ("Mars", "Moon", "conjunction"): 18,
    ("Mars", "Moon", "quincunx"): 10,
    ("Saturn", "Moon", "conjunction"): 22,
    ("Saturn", "Moon", "opposition"): 20,
    ("Saturn", "Moon", "square"): 16,
    ("Rahu", "Moon", "conjunction"): 18,
    ("Rahu", "Moon", "opposition"): 16,
    ("Mars", "Venus", "conjunction"): 16,
    ("Mars", "Venus", "opposition"): 18,
    ("Mars", "Venus", "square"): 14,
    ("Saturn", "Venus", "opposition"): 18,
    ("Saturn", "Venus", "square"): 14,
    ("Saturn", "Venus", "conjunction"): 16,
    ("Sun", "Moon", "opposition"): 14,
    ("Sun", "Moon", "square"): 12,
    ("Mars", "Ascendant", "conjunction"): 12,
    ("Mars", "Ascendant", "opposition"): 14,
    ("Mars", "Ascendant", "square"): 10,
    ("Saturn", "Ascendant", "conjunction"): 14,
    ("Saturn", "Ascendant", "opposition"): 16,
    ("Ketu", "Moon", "conjunction"): 14,
}

_ASPECT_TARGETS: dict[str, float] = {
    "conjunction": 0.0,
    "opposition": 180.0,
    "square": 90.0,
    "quincunx": 150.0,
}

_ORB_TOLERANCES: dict[str, float] = {
    "conjunction": 5.0,
    "opposition": 5.0,
    "square": 4.0,
    "quincunx": 3.0,
}

_DOMINANT_THEME_TEMPLATES: dict[tuple[str, str], str] = {
    ("Mars", "Moon"): "Mars-Moon friction — reactive, emotionally charged conflict pattern",
    ("Saturn", "Moon"): "Saturn-Moon suppression — emotional distance and chronic resentment",
    ("Mars", "Venus"): "Mars-Venus volatility — passionate but explosive relational friction",
    ("Saturn", "Venus"): "Saturn-Venus strain — emotional withholding and relational contraction",
    ("Sun", "Moon"): "Sun-Moon polarity — ego-emotion clash, competing needs for dominance and nurturing",
    ("Rahu", "Moon"): "Rahu-Moon obsession — compulsive emotional entanglement and unpredictability",
    ("Ketu", "Moon"): "Ketu-Moon detachment — emotional unavailability and karmic disconnection",
    ("Mars", "Ascendant"): "Mars-Ascendant aggression — direct confrontational energy in the relationship",
    ("Saturn", "Ascendant"): "Saturn-Ascendant inhibition — restrictive and burdensome dynamic",
}


class SynastryTension(BaseModel):
    person_1_planet: str
    person_2_point: str
    aspect: str
    orb_degrees: float
    tension_score: float
    note: str

    @field_validator("orb_degrees")
    @classmethod
    def round_orb(cls, v: float) -> float:
        return round(v, 2)

    @field_validator("tension_score")
    @classmethod
    def round_score(cls, v: float) -> float:
        return round(v, 2)


class SynastryReport(BaseModel):
    synastry_tensions: list[SynastryTension]
    overall_synastry_tension: float
    dominant_theme: str

    @field_validator("overall_synastry_tension")
    @classmethod
    def cap_tension(cls, v: float) -> float:
        return min(round(v, 2), 100.0)


class SynastryAnalyzer:
    @staticmethod
    def _angular_distance(lon1: float, lon2: float) -> float:
        diff = abs((lon1 % 360.0) - (lon2 % 360.0))
        if diff > 180.0:
            diff = 360.0 - diff
        return diff

    @staticmethod
    def _detect_aspect(lon1: float, lon2: float) -> tuple[str, float] | None:
        dist = SynastryAnalyzer._angular_distance(lon1, lon2)
        for aspect, target in _ASPECT_TARGETS.items():
            orb = abs(dist - target)
            if orb <= _ORB_TOLERANCES[aspect]:
                return aspect, round(orb, 4)
        return None

    @staticmethod
    def _get_score(planet: str, point: str, aspect: str, weights: dict | None) -> float:
        key = (planet, point, aspect)
        if weights:
            score = weights.get(key)
            if score is not None:
                return float(score)
        return float(DEFAULT_SCORES.get(key, 8.0))

    @staticmethod
    def _get_sensitive_points(chart: NatalChart) -> dict[str, float]:
        points: dict[str, float] = {}

        moon = chart.planets.get("Moon")
        if moon is not None:
            points["Moon"] = moon.longitude

        venus = chart.planets.get("Venus")
        if venus is not None:
            points["Venus"] = venus.longitude

        if chart.birth_time_provided:
            if chart.houses:
                asc_cusp = next((h for h in chart.houses if h.house == 1), None)
                if asc_cusp is not None:
                    points["Ascendant"] = asc_cusp.longitude

                seventh_cusp = next((h for h in chart.houses if h.house == 7), None)
                if seventh_cusp is not None:
                    points["7th_lord"] = seventh_cusp.longitude

        return points

    @staticmethod
    def _build_note(planet: str, point: str, aspect: str, orb: float, direction: str) -> str:
        return (
            f"{direction} {planet} {aspect} natal {point} "
            f"(orb {orb:.1f}°) — malefic cross-chart tension"
        )

    @staticmethod
    def _moon_shad_ashtak(chart1: NatalChart, chart2: NatalChart) -> float | None:
        moon1 = chart1.planets.get("Moon")
        moon2 = chart2.planets.get("Moon")
        if moon1 is None or moon2 is None:
            return None
        # Compute sign index from longitude directly — don't trust moon.sign field
        idx1 = int(moon1.longitude % 360.0 // 30)
        idx2 = int(moon2.longitude % 360.0 // 30)
        distance = (idx2 - idx1) % 12
        if distance in (5, 7):
            return 16.0
        return None

    @staticmethod
    def _moon_moon_square(chart1: NatalChart, chart2: NatalChart) -> float | None:
        moon1 = chart1.planets.get("Moon")
        moon2 = chart2.planets.get("Moon")
        if moon1 is None or moon2 is None:
            return None
        result = SynastryAnalyzer._detect_aspect(moon1.longitude, moon2.longitude)
        if result is not None and result[0] == "square":
            return 12.0
        return None

    @staticmethod
    def _seventh_lord_eighth_lord_conjunction(
        chart1: NatalChart, chart2: NatalChart
    ) -> float | None:
        lord7 = chart1.house_lord.get(7)
        lord8 = chart2.house_lord.get(8)
        if lord7 is None or lord8 is None:
            return None
        planet7 = chart1.planets.get(lord7)
        planet8 = chart2.planets.get(lord8)
        if planet7 is None or planet8 is None:
            return None
        dist = SynastryAnalyzer._angular_distance(planet7.longitude, planet8.longitude)
        if dist <= 5.0:
            return 14.0
        return None

    def analyze(
        self,
        chart1: NatalChart,
        chart2: NatalChart,
        weights: dict | None = None,
    ) -> SynastryReport:
        tensions: list[SynastryTension] = []
        seen: set[tuple[str, str, str, str]] = set()

        def _check_direction(
            source: NatalChart,
            target: NatalChart,
            direction_label: str,
        ) -> None:
            target_points = self._get_sensitive_points(target)
            for planet_name in MALEFICS:
                planet_pos = source.planets.get(planet_name)
                if planet_pos is None:
                    continue
                for point_name, point_lon in target_points.items():
                    result = self._detect_aspect(planet_pos.longitude, point_lon)
                    if result is None:
                        continue
                    aspect, orb = result
                    dedup_key = tuple(sorted([planet_name, point_name])) + (aspect, direction_label)
                    rev_key = tuple(sorted([planet_name, point_name])) + (aspect, _opposite_dir(direction_label))
                    if dedup_key in seen or rev_key in seen:
                        continue
                    seen.add(dedup_key)
                    score = self._get_score(planet_name, point_name, aspect, weights)
                    note = self._build_note(planet_name, point_name, aspect, orb, direction_label)
                    tensions.append(
                        SynastryTension(
                            person_1_planet=planet_name,
                            person_2_point=point_name,
                            aspect=aspect,
                            orb_degrees=orb,
                            tension_score=score,
                            note=note,
                        )
                    )

        _check_direction(chart1, chart2, "P1→P2")
        _check_direction(chart2, chart1, "P2→P1")

        shad = self._moon_shad_ashtak(chart1, chart2)
        if shad is not None:
            tensions.append(
                SynastryTension(
                    person_1_planet="Moon",
                    person_2_point="Moon",
                    aspect="6/8-shad-ashtak",
                    orb_degrees=0.0,
                    tension_score=shad,
                    note="Moon-Moon 6/8 relationship (shad-ashtak) — inherent emotional incompatibility",
                )
            )

        sq = self._moon_moon_square(chart1, chart2)
        if sq is not None:
            tensions.append(
                SynastryTension(
                    person_1_planet="Moon",
                    person_2_point="Moon",
                    aspect="square",
                    orb_degrees=round(
                        abs(
                            self._angular_distance(
                                chart1.planets["Moon"].longitude,
                                chart2.planets["Moon"].longitude,
                            )
                            - 90.0
                        ),
                        2,
                    ),
                    tension_score=sq,
                    note="Moon-Moon square — emotional friction and conflicting instinctive responses",
                )
            )

        conj14 = self._seventh_lord_eighth_lord_conjunction(chart1, chart2)
        if conj14 is not None:
            tensions.append(
                SynastryTension(
                    person_1_planet=f"7th-lord({chart1.house_lord.get(7)})",
                    person_2_point=f"8th-lord({chart2.house_lord.get(8)})",
                    aspect="conjunction",
                    orb_degrees=round(
                        self._angular_distance(
                            chart1.planets[chart1.house_lord[7]].longitude,
                            chart2.planets[chart2.house_lord[8]].longitude,
                        ),
                        2,
                    ),
                    tension_score=14.0,
                    note="P1 7th lord conjunct P2 8th lord — partnership meets transformation/disruption",
                )
            )

        conj41 = self._seventh_lord_eighth_lord_conjunction(chart2, chart1)
        if conj41 is not None:
            tensions.append(
                SynastryTension(
                    person_1_planet=f"7th-lord({chart2.house_lord.get(7)})",
                    person_2_point=f"8th-lord({chart1.house_lord.get(8)})",
                    aspect="conjunction",
                    orb_degrees=round(
                        self._angular_distance(
                            chart2.planets[chart2.house_lord[7]].longitude,
                            chart1.planets[chart1.house_lord[8]].longitude,
                        ),
                        2,
                    ),
                    tension_score=14.0,
                    note="P2 7th lord conjunct P1 8th lord — partnership meets transformation/disruption",
                )
            )

        total = sum(t.tension_score for t in tensions)
        dominant = _build_dominant_theme(tensions)

        return SynastryReport(
            synastry_tensions=tensions,
            overall_synastry_tension=total,
            dominant_theme=dominant,
        )


def _opposite_dir(d: str) -> str:
    return "P2→P1" if d == "P1→P2" else "P1→P2"


def _build_dominant_theme(tensions: list[SynastryTension]) -> str:
    if not tensions:
        return "No significant cross-chart malefic tensions detected"

    top = max(tensions, key=lambda t: t.tension_score)

    planet = top.person_1_planet.split("(")[0].rstrip("-lord")
    point = top.person_2_point.split("(")[0].rstrip("-lord")

    key: tuple[str, str] | None = None
    for p in MALEFICS:
        for pt in ("Moon", "Venus", "Ascendant", "7th_lord"):
            if p in top.person_1_planet and pt in top.person_2_point:
                key = (p, pt)
                break
        if key:
            break

    if key and key in _DOMINANT_THEME_TEMPLATES:
        return _DOMINANT_THEME_TEMPLATES[key]

    return (
        f"{planet}-{point} tension — "
        f"{top.aspect} cross-chart affliction (score {top.tension_score:.0f})"
    )
