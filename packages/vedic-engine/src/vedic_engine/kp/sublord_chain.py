from __future__ import annotations

import bisect
from typing import TypedDict

from ephemeris.models import SIGNS
from vedic_engine.kp.models import SublordChain
from vedic_engine.parashari.models import SIGN_LORDS

DASHA_SEQUENCE: list[str] = [
    "Ketu", "Venus", "Sun", "Moon", "Mars",
    "Rahu", "Jupiter", "Saturn", "Mercury",
]

DASHA_YEARS: dict[str, int] = {
    "Ketu": 7, "Venus": 20, "Sun": 6, "Moon": 10, "Mars": 7,
    "Rahu": 18, "Jupiter": 16, "Saturn": 19, "Mercury": 17,
}

# Nakshatra lords follow the same repeating Vimshottari sequence for all 27 nakshatras.
_NAKSHATRA_LORDS: list[str] = [
    "Ketu", "Venus", "Sun", "Moon", "Mars", "Rahu", "Jupiter", "Saturn", "Mercury",
    "Ketu", "Venus", "Sun", "Moon", "Mars", "Rahu", "Jupiter", "Saturn", "Mercury",
    "Ketu", "Venus", "Sun", "Moon", "Mars", "Rahu", "Jupiter", "Saturn", "Mercury",
]

_NAKSHATRA_SPAN: float = 360.0 / 27.0  # 13.3333... degrees
_TOTAL_DASHA_YEARS: int = 120


class _SubEntry(TypedDict):
    start: float
    end: float
    sign_lord: str
    star_lord: str
    sub_lord: str


def _build_sub_table() -> list[_SubEntry]:
    """Build the complete KP sub-division table covering 0–360 degrees.

    Within each nakshatra the sub-division starts from the nakshatra lord and
    cycles forward through DASHA_SEQUENCE.  Sub widths are proportional to
    dasha years so that all 9 subs fill exactly one nakshatra span.

    Each nakshatra is anchored at nak_idx * _NAKSHATRA_SPAN to avoid floating-
    point accumulation errors that would shift nakshatra boundaries away from
    their exact theoretical positions.
    """
    table: list[_SubEntry] = []

    for nak_idx in range(27):
        nak_lord = _NAKSHATRA_LORDS[nak_idx]
        nak_start = nak_idx * _NAKSHATRA_SPAN

        start_seq_idx = DASHA_SEQUENCE.index(nak_lord)

        sub_cursor: float = nak_start
        for sub_offset in range(9):
            seq_idx = (start_seq_idx + sub_offset) % 9
            sub_planet = DASHA_SEQUENCE[seq_idx]
            sub_width = (DASHA_YEARS[sub_planet] / _TOTAL_DASHA_YEARS) * _NAKSHATRA_SPAN

            entry_end = sub_cursor + sub_width

            mid_lon = (sub_cursor + entry_end) / 2.0
            sign_lord_entry = SIGN_LORDS[SIGNS[int(mid_lon % 360.0 // 30)]]

            table.append(
                _SubEntry(
                    start=sub_cursor,
                    end=entry_end,
                    sign_lord=sign_lord_entry,
                    star_lord=nak_lord,
                    sub_lord=sub_planet,
                )
            )
            sub_cursor = entry_end

    return table


# Precomputed at module import — never recomputed per call.
_SUB_TABLE: list[_SubEntry] = _build_sub_table()
# Parallel list of start values for bisect lookups.
_SUB_STARTS: list[float] = [e["start"] for e in _SUB_TABLE]


class KPSublordChain:
    @classmethod
    def validate_table(cls) -> None:
        """Verify the table has no gaps, no overlaps, and spans exactly 360°."""
        tolerance = 1e-9

        if abs(_SUB_TABLE[0]["start"]) > tolerance:
            raise ValueError(
                f"Table does not start at 0°: first entry starts at {_SUB_TABLE[0]['start']}"
            )

        for i in range(1, len(_SUB_TABLE)):
            gap = _SUB_TABLE[i]["start"] - _SUB_TABLE[i - 1]["end"]
            if abs(gap) > tolerance:
                raise ValueError(
                    f"Gap/overlap between entries {i-1} and {i}: "
                    f"end={_SUB_TABLE[i-1]['end']}, next start={_SUB_TABLE[i]['start']}, diff={gap}"
                )

        total = _SUB_TABLE[-1]["end"] - _SUB_TABLE[0]["start"]
        if abs(total - 360.0) > tolerance:
            raise ValueError(f"Table total span is {total}°, expected 360°")

    @classmethod
    def get_sublord_chain(cls, longitude: float) -> SublordChain:
        lon = longitude % 360.0

        # bisect_right gives the insertion point after any entry whose start <= lon.
        # Subtract 1 to get the entry whose start is <= lon.
        idx = bisect.bisect_right(_SUB_STARTS, lon) - 1

        # Clamp to valid range (handles lon == 360.0 edge after modulo).
        idx = max(0, min(idx, len(_SUB_TABLE) - 1))

        entry = _SUB_TABLE[idx]

        # Recompute sign lord from the actual longitude for precision.
        sign = SIGNS[int(lon // 30)]
        sign_lord = SIGN_LORDS[sign]

        return SublordChain(
            longitude=longitude,
            sign_lord=sign_lord,
            star_lord=entry["star_lord"],
            sub_lord=entry["sub_lord"],
        )

    @classmethod
    def get_house_sublord(cls, house_cusp_longitude: float) -> str:
        return cls.get_sublord_chain(house_cusp_longitude).sub_lord


# Validate at module load — a corrupt table would silently corrupt all downstream output.
KPSublordChain.validate_table()
