from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel


class ScoredDay(BaseModel):
    date: date
    raw_score: float  # 0-100 (before normalization)
    transit_score: float
    dasha_score: float
    synastry_score: float  # flat baseline from synastry report
    kp_score: float
    signals: list[str]  # human-readable signal descriptions that fired


class SignalHit(BaseModel):
    signal_name: str
    score: float
    description: str


class KPConfirmation(BaseModel):
    confirmed: bool
    sublord_note: str


class ConflictWindow(BaseModel):
    start: date
    end: date
    peak_date: date
    conflict_score: float  # 0-100
    severity: str  # "high" | "moderate" | "low"
    primary_signals: list[str]
    kp_confirmation: KPConfirmation
    explanation: str


class QuietPeriod(BaseModel):
    start: date
    end: date
    note: str


class ConflictReport(BaseModel):
    couple: list[str]  # [name1, name2]
    analysis_window: dict  # {"start": date, "end": date}
    conflict_windows: list[ConflictWindow]
    quiet_periods: list[QuietPeriod]
    confidence: str  # "high" | "reduced"
    birth_time_caveat: Optional[str]
