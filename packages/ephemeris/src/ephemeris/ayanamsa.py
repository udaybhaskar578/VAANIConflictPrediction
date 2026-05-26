import swisseph as swe

from ephemeris.models import AyanamsaMode

AYANAMSA_MAP: dict[AyanamsaMode, int] = {
    AyanamsaMode.LAHIRI: swe.SIDM_LAHIRI,
    AyanamsaMode.KP: swe.SIDM_KRISHNAMURTI,
    AyanamsaMode.RAMAN: swe.SIDM_RAMAN,
    AyanamsaMode.YUKTESHWAR: swe.SIDM_YUKTESHWAR,
}


def get_ayanamsa(mode: AyanamsaMode) -> int:
    """Return the pyswisseph sidereal mode constant."""
    return AYANAMSA_MAP[mode]
