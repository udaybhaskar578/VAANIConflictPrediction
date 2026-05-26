from __future__ import annotations

from types import SimpleNamespace

from ephemeris.models import AyanamsaMode
from ephemeris.swisseph_wrapper import SwissEphWrapper
from vedic_engine.kp.models import KPChart
from vedic_engine.kp.sublord_chain import KPSublordChain


class PlacidusCalculator:
    def compute_kp_chart(
        self,
        natal_input: SimpleNamespace,
        jd: float,
        lat: float,
        lon: float,
        wrapper: SwissEphWrapper,
        birth_time_provided: bool = True,
    ) -> KPChart:
        house_cusps = wrapper.compute_house_cusps(
            jd, lat, lon, AyanamsaMode.KP, system="P"
        )
        planet_positions = wrapper.compute_planet_positions(jd, AyanamsaMode.KP)
        planets_dict = {p.planet: p for p in planet_positions}

        cusp_sublords: dict[int, str] = {}
        for cusp in house_cusps:
            cusp_sublords[cusp.house] = KPSublordChain.get_house_sublord(cusp.longitude)

        return KPChart(
            chart_id=natal_input.chart_id,
            name=natal_input.name,
            birth_time_provided=birth_time_provided,
            house_cusps=house_cusps,
            planets=planets_dict,
            cusp_sublords=cusp_sublords,
        )
