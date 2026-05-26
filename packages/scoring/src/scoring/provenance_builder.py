from __future__ import annotations

from vedic_engine.parashari.models import DashaPeriod, TransitHit

from scoring.models import KPConfirmation

# Score assigned to a confirmed KP signal (used in signal list labels)
_DEFAULT_KP_SCORE = 22.0

_DASHA_TENDENCY_SCORES: dict[str, float] = {
    "high": 25.0,
    "moderate": 15.0,
    "low": 8.0,
    "minimal": 3.0,
}


class ProvenanceBuilder:
    """Builds human-readable signal lists and explanation strings."""

    def build_signal_list(
        self,
        transit_hits: list[TransitHit],
        dasha_period_1: DashaPeriod | None,
        dasha_period_2: DashaPeriod | None,
        kp_1: KPConfirmation,
        kp_2: KPConfirmation,
        kp_score: float = _DEFAULT_KP_SCORE,
    ) -> list[str]:
        """Return human-readable signal strings for a given day."""
        signals: list[str] = []

        for hit in transit_hits:
            signals.append(
                f"{hit.transiting_planet} {hit.aspect_type} {hit.natal_point}"
                f" (score: {hit.stress_score:.0f})"
            )

        for period in (dasha_period_1, dasha_period_2):
            if period is None:
                continue
            dasha_score = _DASHA_TENDENCY_SCORES.get(period.conflict_tendency, 6.0)
            signals.append(
                f"{period.dasha_lord}-{period.antardasha_lord} antardasha active"
                f" (score: {dasha_score:.0f})"
            )

        if kp_1.confirmed:
            signals.append(f"KP 7th sublord confirms conflict (score: {kp_score:.0f})")
        if kp_2.confirmed:
            signals.append(f"KP 7th sublord confirms conflict (score: {kp_score:.0f})")

        return signals

    def build_explanation(
        self,
        primary_signals: list[str],
        synastry_tension: float,
    ) -> str:
        """Return a one-paragraph explanation string from top signals."""
        if not primary_signals:
            return (
                f"Elevated stress signals detected. "
                f"Synastry baseline tension: {synastry_tension:.0f}."
            )

        top = primary_signals[0]
        if len(primary_signals) > 1:
            second = primary_signals[1]
            return (
                f"Compound malefic activation across both charts. "
                f"{top}. {second}. "
                f"Synastry baseline tension: {synastry_tension:.0f}."
            )

        return (
            f"Compound malefic activation across both charts. "
            f"{top}. "
            f"Synastry baseline tension: {synastry_tension:.0f}."
        )
