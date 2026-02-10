from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Confidence(Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    NOISE = "NOISE"

    @classmethod
    def from_score(cls, score: float) -> Confidence:
        if score >= 75:
            return cls.HIGH
        if score >= 50:
            return cls.MEDIUM
        if score >= 25:
            return cls.LOW
        return cls.NOISE


@dataclass
class FilterResult:
    name: str
    triggered: bool
    sub_score: float  # 0.0 - 1.0
    detail: str = ""
    data: dict = field(default_factory=dict)


@dataclass
class FlaggedWallet:
    address: str
    market_slug: str
    market_question: str
    confidence_score: float
    confidence_tier: Confidence
    filter_results: list[FilterResult]
    total_volume_usd: float = 0.0
    pnl_usd: float = 0.0
    first_trade_time: datetime | None = None
    last_trade_time: datetime | None = None

    @property
    def triggered_flags(self) -> list[FilterResult]:
        return [f for f in self.filter_results if f.triggered]

    @property
    def flag_summary(self) -> list[str]:
        summaries = []
        for f in self.triggered_flags:
            summaries.append(f.detail if f.detail else f.name)
        return summaries


@dataclass
class ScanResult:
    scan_start: datetime
    scan_end: datetime
    lookback_days: int
    total_wallets_scanned: int
    flagged_wallets: list[FlaggedWallet]

    @property
    def by_confidence(self) -> dict[Confidence, list[FlaggedWallet]]:
        result: dict[Confidence, list[FlaggedWallet]] = {c: [] for c in Confidence}
        for w in self.flagged_wallets:
            result[w.confidence_tier].append(w)
        return result

    @property
    def high_confidence_count(self) -> int:
        return len(self.by_confidence[Confidence.HIGH])

    @property
    def medium_confidence_count(self) -> int:
        return len(self.by_confidence[Confidence.MEDIUM])
