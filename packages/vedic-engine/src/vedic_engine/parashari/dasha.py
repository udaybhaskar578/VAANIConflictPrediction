from __future__ import annotations

from datetime import date, timedelta

from ephemeris.models import PlanetPosition

from vedic_engine.parashari.models import DashaPeriod, NATURAL_MALEFICS

DASHA_SEQUENCE: list[str] = [
    "Ketu", "Venus", "Sun", "Moon", "Mars", "Rahu", "Jupiter", "Saturn", "Mercury"
]

DASHA_YEARS: dict[str, int] = {
    "Ketu": 7,
    "Venus": 20,
    "Sun": 6,
    "Moon": 10,
    "Mars": 7,
    "Rahu": 18,
    "Jupiter": 16,
    "Saturn": 19,
    "Mercury": 17,
}

TOTAL_YEARS: int = 120

NAKSHATRA_DASHA_LORD: dict[str, str] = {
    "Ashwini": "Ketu",
    "Bharani": "Venus",
    "Krittika": "Sun",
    "Rohini": "Moon",
    "Mrigashira": "Mars",
    "Ardra": "Rahu",
    "Punarvasu": "Jupiter",
    "Pushya": "Saturn",
    "Ashlesha": "Mercury",
    "Magha": "Ketu",
    "Purva Phalguni": "Venus",
    "Uttara Phalguni": "Sun",
    "Hasta": "Moon",
    "Chitra": "Mars",
    "Swati": "Rahu",
    "Vishakha": "Jupiter",
    "Anuradha": "Saturn",
    "Jyeshtha": "Mercury",
    "Mula": "Ketu",
    "Purva Ashadha": "Venus",
    "Uttara Ashadha": "Sun",
    "Shravana": "Moon",
    "Dhanishtha": "Mars",
    "Shatabhisha": "Rahu",
    "Purva Bhadrapada": "Jupiter",
    "Uttara Bhadrapada": "Saturn",
    "Revati": "Mercury",
}

# Natural enemies per BPHS
NATURAL_ENEMIES: dict[str, set[str]] = {
    "Sun": {"Saturn", "Venus"},
    "Moon": set(),
    "Mars": {"Mercury"},
    "Mercury": {"Moon"},
    "Jupiter": {"Mercury", "Venus"},
    "Venus": {"Sun", "Moon"},
    "Saturn": {"Sun", "Moon", "Mars"},
    "Rahu": {"Sun", "Mars", "Jupiter"},
    "Ketu": {"Sun", "Moon"},
}

_NAKSHATRA_SPAN: float = 360.0 / 27.0
_DAYS_PER_YEAR: float = 365.25


def _conflict_tendency(lord_a: str, lord_b: str) -> tuple[str, str]:
    both_malefic = lord_a in NATURAL_MALEFICS and lord_b in NATURAL_MALEFICS
    are_enemies = (
        lord_b in NATURAL_ENEMIES.get(lord_a, set())
        or lord_a in NATURAL_ENEMIES.get(lord_b, set())
    )

    if both_malefic and are_enemies:
        tendency = "high"
        note = f"{lord_a}-{lord_b}: maximum conflict combination — mutual malefics and natural enemies"
    elif both_malefic:
        tendency = "moderate"
        note = f"{lord_a}-{lord_b}: both natural malefics — elevated tension"
    elif are_enemies:
        tendency = "moderate"
        note = f"{lord_a}-{lord_b}: natural enemies — inherent friction between period lords"
    elif lord_a in NATURAL_MALEFICS or lord_b in NATURAL_MALEFICS:
        tendency = "low"
        note = f"{lord_a}-{lord_b}: one malefic period lord — mild stress potential"
    else:
        tendency = "minimal"
        note = f"{lord_a}-{lord_b}: both benefics — low conflict tendency"

    return tendency, note


def get_dasha_start(
    moon_position: PlanetPosition, dob: date
) -> tuple[str, date, float]:
    nakshatra = moon_position.nakshatra
    start_lord = NAKSHATRA_DASHA_LORD[nakshatra]

    degree_in_nakshatra = moon_position.longitude % _NAKSHATRA_SPAN
    balance_fraction = 1.0 - (degree_in_nakshatra / _NAKSHATRA_SPAN)

    elapsed_days = (1.0 - balance_fraction) * DASHA_YEARS[start_lord] * _DAYS_PER_YEAR
    dasha_start = dob - timedelta(days=elapsed_days)

    return start_lord, dasha_start, balance_fraction


def get_dasha_periods(
    moon_position: PlanetPosition,
    dob: date,
    start_date: date,
    end_date: date,
) -> list[DashaPeriod]:
    start_lord, dasha_start, balance_fraction = get_dasha_start(moon_position, dob)

    start_index = DASHA_SEQUENCE.index(start_lord)
    periods: list[DashaPeriod] = []

    maha_start = dasha_start
    # Iterate mahadasha periods until we pass end_date
    for maha_offset in range(len(DASHA_SEQUENCE) * 20):
        maha_index = (start_index + maha_offset) % len(DASHA_SEQUENCE)
        maha_lord = DASHA_SEQUENCE[maha_index]
        maha_days = DASHA_YEARS[maha_lord] * _DAYS_PER_YEAR
        maha_end = maha_start + timedelta(days=maha_days)

        if maha_start > end_date:
            break

        # Build antardasha periods within this mahadasha
        antar_start_index = maha_index
        antar_start = maha_start

        for antar_offset in range(len(DASHA_SEQUENCE)):
            antar_index = (antar_start_index + antar_offset) % len(DASHA_SEQUENCE)
            antar_lord = DASHA_SEQUENCE[antar_index]
            antar_days = (
                DASHA_YEARS[maha_lord] * DASHA_YEARS[antar_lord] / TOTAL_YEARS
            ) * _DAYS_PER_YEAR
            antar_end = antar_start + timedelta(days=antar_days)

            # Only include periods that overlap [start_date, end_date]
            if antar_end > start_date and antar_start <= end_date:
                tendency, note = _conflict_tendency(maha_lord, antar_lord)
                periods.append(
                    DashaPeriod(
                        dasha_lord=maha_lord,
                        antardasha_lord=antar_lord,
                        start=antar_start,
                        end=antar_end,
                        conflict_tendency=tendency,
                        notes=note,
                    )
                )

            antar_start = antar_end
            if antar_start > end_date:
                break

        maha_start = maha_end

    return periods


class VimshottariDasha:
    def get_dasha_start(
        self, moon_position: PlanetPosition, dob: date
    ) -> tuple[str, date, float]:
        return get_dasha_start(moon_position, dob)

    def get_dasha_periods(
        self,
        moon_position: PlanetPosition,
        dob: date,
        start_date: date,
        end_date: date,
    ) -> list[DashaPeriod]:
        return get_dasha_periods(moon_position, dob, start_date, end_date)
