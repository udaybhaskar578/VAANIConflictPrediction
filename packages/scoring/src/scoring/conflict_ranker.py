from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from vedic_engine.parashari.models import DashaPeriod, NatalChart, TransitHit
from vedic_engine.parashari.synastry import SynastryReport

from scoring.models import ConflictWindow, KPConfirmation, QuietPeriod, ScoredDay
from scoring.provenance_builder import ProvenanceBuilder
from scoring.weights_loader import WeightsConfig

# Minimum quiet-period length to include in output
_MIN_QUIET_DAYS = 3

# Default KP score used when a confirmation fires but no specific sublord data present
_DEFAULT_KP_CONFIRMED_SCORE = 22.0

# Mapping from conflict_tendency string → raw dasha score (pre-weight)
_TENDENCY_SCORE: dict[str, float] = {
    "high": 25.0,
    "moderate": 15.0,
    "low": 8.0,
    "minimal": 3.0,
}


class ConflictRanker:
    """Combines pre-computed astrological signals into ranked conflict windows."""

    def __init__(self, weights: WeightsConfig) -> None:
        self._weights = weights
        self._provenance = ProvenanceBuilder()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def rank(
        self,
        chart1: NatalChart,
        chart2: NatalChart,
        dasha_periods_1: list[DashaPeriod],
        dasha_periods_2: list[DashaPeriod],
        transit_hits_1: list[TransitHit],
        transit_hits_2: list[TransitHit],
        synastry_report: SynastryReport,
        kp_confirmation_1: KPConfirmation,
        kp_confirmation_2: KPConfirmation,
        start_date: date,
        end_date: date,
    ) -> tuple[list[ConflictWindow], list[QuietPeriod]]:
        """Score every day in [start_date, end_date] and return ranked windows."""
        scoring_cfg = self._weights.scoring
        signal_weights: dict[str, float] = scoring_cfg.get("signal_weights", {})

        w_transits: float = signal_weights.get("parashari_transits", 0.35)
        w_dasha: float = signal_weights.get("parashari_dasha", 0.30)
        w_synastry: float = signal_weights.get("parashari_synastry", 0.20)
        w_kp: float = signal_weights.get("kp_confirmation", 0.15)

        conflict_threshold: float = float(scoring_cfg.get("conflict_threshold", 58))
        quiet_threshold: float = float(scoring_cfg.get("quiet_threshold", 28))
        merge_gap: int = int(scoring_cfg.get("window_merge_gap_days", 2))
        score_cap: float = float(scoring_cfg.get("score_normalization_cap", 100))

        # Pre-index hits by date for O(1) lookup per day
        hits_by_date_1 = _index_hits_by_date(transit_hits_1)
        hits_by_date_2 = _index_hits_by_date(transit_hits_2)

        # Synastry baseline is flat — compute once
        synastry_raw = synastry_report.overall_synastry_tension
        synastry_score_per_day = synastry_raw * w_synastry

        # KP scores — same every day (binary yes/no)
        kp_raw = 0.0
        if kp_confirmation_1.confirmed:
            kp_raw += _DEFAULT_KP_CONFIRMED_SCORE
        if kp_confirmation_2.confirmed:
            kp_raw += _DEFAULT_KP_CONFIRMED_SCORE
        kp_score_per_day = kp_raw * w_kp

        # Build one ScoredDay per day
        scored_days: list[ScoredDay] = []
        current = start_date
        while current <= end_date:
            day_hits_1 = hits_by_date_1.get(current, [])
            day_hits_2 = hits_by_date_2.get(current, [])
            all_hits = day_hits_1 + day_hits_2

            transit_score = self._compute_transit_score(all_hits) * w_transits
            dasha_score = self._compute_dasha_score(
                current, dasha_periods_1, dasha_periods_2
            ) * w_dasha

            raw_total = transit_score + dasha_score + synastry_score_per_day + kp_score_per_day
            capped = min(raw_total, score_cap)

            # Gather signals for this day
            active_dasha_1 = _find_active_period(current, dasha_periods_1)
            active_dasha_2 = _find_active_period(current, dasha_periods_2)
            day_signals = self._gather_signals(
                all_hits,
                active_dasha_1,
                active_dasha_2,
                kp_confirmation_1,
                kp_confirmation_2,
                transit_score,
                dasha_score,
                kp_score_per_day,
            )

            scored_days.append(
                ScoredDay(
                    date=current,
                    raw_score=capped,
                    transit_score=transit_score,
                    dasha_score=dasha_score,
                    synastry_score=synastry_score_per_day,
                    kp_score=kp_score_per_day,
                    signals=day_signals,
                )
            )
            current += timedelta(days=1)

        conflict_windows = self._build_conflict_windows(
            scored_days,
            conflict_threshold,
            merge_gap,
            kp_confirmation_1,
            kp_confirmation_2,
            synastry_raw,
        )
        quiet_periods = self._build_quiet_periods(scored_days, quiet_threshold)

        return conflict_windows, quiet_periods

    # ------------------------------------------------------------------
    # Per-day component scorers
    # ------------------------------------------------------------------

    def _compute_transit_score(self, hits: list[TransitHit]) -> float:
        """Sum stress scores with ashtakavarga modifiers."""
        avarga_cfg: dict[str, Any] = self._weights.parashari.get("ashtakavarga", {})
        low_threshold: int = int(avarga_cfg.get("low_bindus_threshold", 3))
        high_threshold: int = int(avarga_cfg.get("high_bindus_threshold", 5))
        low_mult: float = float(avarga_cfg.get("low_bindus_multiplier", 1.35))
        high_mult: float = float(avarga_cfg.get("high_bindus_multiplier", 0.65))

        total = 0.0
        for hit in hits:
            bindus = hit.ashtakavarga_bindus
            if bindus <= low_threshold:
                mult = low_mult
            elif bindus >= high_threshold:
                mult = high_mult
            else:
                mult = 1.0
            total += hit.stress_score * mult
        return total

    def _compute_dasha_score(
        self,
        day: date,
        periods_1: list[DashaPeriod],
        periods_2: list[DashaPeriod],
    ) -> float:
        """Map active dasha conflict_tendency to numeric score, sum both persons."""
        total = 0.0
        for period in (_find_active_period(day, periods_1), _find_active_period(day, periods_2)):
            if period is None:
                continue
            total += _TENDENCY_SCORE.get(period.conflict_tendency, 6.0)
        return total

    # ------------------------------------------------------------------
    # Signal gathering (for provenance)
    # ------------------------------------------------------------------

    def _gather_signals(
        self,
        hits: list[TransitHit],
        dasha_1: DashaPeriod | None,
        dasha_2: DashaPeriod | None,
        kp_1: KPConfirmation,
        kp_2: KPConfirmation,
        transit_score: float,
        dasha_score: float,
        kp_score: float,
    ) -> list[str]:
        """Collect signal strings for any signal contributing >= 5 points to this day."""
        signals: list[str] = []

        # Transit hits — check contribution threshold individually
        for hit in hits:
            avarga_cfg: dict[str, Any] = self._weights.parashari.get("ashtakavarga", {})
            low_threshold: int = int(avarga_cfg.get("low_bindus_threshold", 3))
            high_threshold: int = int(avarga_cfg.get("high_bindus_threshold", 5))
            low_mult: float = float(avarga_cfg.get("low_bindus_multiplier", 1.35))
            high_mult: float = float(avarga_cfg.get("high_bindus_multiplier", 0.65))
            signal_weight = float(
                self._weights.scoring.get("signal_weights", {}).get("parashari_transits", 0.35)
            )

            bindus = hit.ashtakavarga_bindus
            if bindus <= low_threshold:
                mult = low_mult
            elif bindus >= high_threshold:
                mult = high_mult
            else:
                mult = 1.0

            contribution = hit.stress_score * mult * signal_weight
            if contribution >= 5.0:
                signals.append(
                    f"{hit.transiting_planet} {hit.aspect_type} {hit.natal_point}"
                    f" (score: {hit.stress_score:.0f})"
                )

        # Dasha signals
        w_dasha = float(
            self._weights.scoring.get("signal_weights", {}).get("parashari_dasha", 0.30)
        )
        for period in (dasha_1, dasha_2):
            if period is None:
                continue
            raw_d = _TENDENCY_SCORE.get(period.conflict_tendency, 6.0)
            # Each period contributes half of total dasha score (two persons summed)
            contribution = raw_d * w_dasha
            if contribution >= 5.0:
                signals.append(
                    f"{period.dasha_lord}-{period.antardasha_lord} antardasha active"
                    f" (score: {raw_d:.0f})"
                )

        # KP signals
        w_kp = float(
            self._weights.scoring.get("signal_weights", {}).get("kp_confirmation", 0.15)
        )
        for kp in (kp_1, kp_2):
            if kp.confirmed:
                contribution = _DEFAULT_KP_CONFIRMED_SCORE * w_kp
                if contribution >= 5.0:
                    signals.append(
                        f"KP 7th sublord confirms conflict"
                        f" (score: {_DEFAULT_KP_CONFIRMED_SCORE:.0f})"
                    )
                    break  # avoid duplicate if both confirmed — window-level dedup handles it

        return signals

    # ------------------------------------------------------------------
    # Window builders
    # ------------------------------------------------------------------

    def _build_conflict_windows(
        self,
        scored_days: list[ScoredDay],
        threshold: float,
        merge_gap: int,
        kp_1: KPConfirmation,
        kp_2: KPConfirmation,
        synastry_tension: float,
    ) -> list[ConflictWindow]:
        """Identify and merge conflict windows; build ConflictWindow objects."""
        scoring_cfg = self._weights.scoring
        severity_cfg: dict[str, Any] = scoring_cfg.get("severity_labels", {})
        high_threshold: float = float(severity_cfg.get("high", 75))
        moderate_threshold: float = float(severity_cfg.get("moderate", 55))

        conflict_days = [sd for sd in scored_days if sd.raw_score >= threshold]
        if not conflict_days:
            return []

        # Group into raw windows (no merging yet)
        raw_windows: list[list[ScoredDay]] = []
        current_window: list[ScoredDay] = [conflict_days[0]]

        for sd in conflict_days[1:]:
            prev = current_window[-1]
            gap = (sd.date - prev.date).days - 1  # days between (exclusive)
            if gap <= merge_gap:
                current_window.append(sd)
            else:
                raw_windows.append(current_window)
                current_window = [sd]
        raw_windows.append(current_window)

        # Build ConflictWindow objects
        windows: list[ConflictWindow] = []
        for group in raw_windows:
            peak_day = max(group, key=lambda sd: sd.raw_score)
            peak_score = peak_day.raw_score

            if peak_score >= high_threshold:
                severity = "high"
            elif peak_score >= moderate_threshold:
                severity = "moderate"
            else:
                severity = "low"

            # Collect all signals from all days; deduplicate preserving first-seen order
            all_signals: list[str] = []
            seen_signals: set[str] = set()
            for sd in group:
                for sig in sd.signals:
                    if sig not in seen_signals:
                        seen_signals.add(sig)
                        all_signals.append(sig)

            # Pick the KP confirmation that is most descriptive (prefer confirmed)
            kp_confirmation = kp_1 if kp_1.confirmed else kp_2

            explanation = self._provenance.build_explanation(all_signals, synastry_tension)

            windows.append(
                ConflictWindow(
                    start=group[0].date,
                    end=group[-1].date,
                    peak_date=peak_day.date,
                    conflict_score=round(peak_score, 2),
                    severity=severity,
                    primary_signals=all_signals,
                    kp_confirmation=kp_confirmation,
                    explanation=explanation,
                )
            )

        return windows

    def _build_quiet_periods(
        self,
        scored_days: list[ScoredDay],
        threshold: float,
    ) -> list[QuietPeriod]:
        """Identify quiet (low-score) periods >= _MIN_QUIET_DAYS long."""
        quiet_days = [sd for sd in scored_days if sd.raw_score <= threshold]
        if not quiet_days:
            return []

        # Group consecutive quiet days
        raw_groups: list[list[ScoredDay]] = []
        current_group: list[ScoredDay] = [quiet_days[0]]

        for sd in quiet_days[1:]:
            prev = current_group[-1]
            if (sd.date - prev.date).days == 1:
                current_group.append(sd)
            else:
                raw_groups.append(current_group)
                current_group = [sd]
        raw_groups.append(current_group)

        quiet_periods: list[QuietPeriod] = []
        for group in raw_groups:
            if len(group) < _MIN_QUIET_DAYS:
                continue
            quiet_periods.append(
                QuietPeriod(
                    start=group[0].date,
                    end=group[-1].date,
                    note="Low malefic activation across both charts",
                )
            )

        return quiet_periods


# ------------------------------------------------------------------
# Module-level helpers
# ------------------------------------------------------------------


def _index_hits_by_date(hits: list[TransitHit]) -> dict[date, list[TransitHit]]:
    index: dict[date, list[TransitHit]] = {}
    for hit in hits:
        index.setdefault(hit.date, []).append(hit)
    return index


def _find_active_period(
    day: date, periods: list[DashaPeriod]
) -> DashaPeriod | None:
    for period in periods:
        if period.start <= day <= period.end:
            return period
    return None
