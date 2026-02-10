from __future__ import annotations

from src.models import Confidence, FilterResult, FlaggedWallet
from config.settings import FilterWeights


# Map filter names to their weight attribute names
FILTER_WEIGHT_MAP = {
    "new_wallet": "new_wallet",
    "large_first_bet": "large_first_bet",
    "late_timing": "late_timing",
    "fast_withdrawal": "fast_withdrawal",
    "binary_only": "binary_only",
    "win_rate": "win_rate",
    "no_hedging": "no_hedging",
    "concentrated": "concentrated",
    "funding_cluster": "funding_cluster",
    "liquidity_ratio": "liquidity_ratio",
}


def compute_confidence(
    filter_results: list[FilterResult], weights: FilterWeights
) -> float:
    """Compute a 0-100 confidence score from individual filter results."""
    total_weight = 0.0
    weighted_sum = 0.0
    for fr in filter_results:
        attr = FILTER_WEIGHT_MAP.get(fr.name)
        if attr is None:
            continue
        w = getattr(weights, attr, 0.0)
        total_weight += w
        weighted_sum += w * fr.sub_score

    if total_weight == 0:
        return 0.0
    # Normalize to 0-100 scale
    return round((weighted_sum / total_weight) * 100, 1)


def build_flagged_wallet(
    wallet: str,
    filter_results: list[FilterResult],
    weights: FilterWeights,
    candidate_info: dict,
) -> FlaggedWallet:
    """Combine filter results into a FlaggedWallet with a confidence score."""
    score = compute_confidence(filter_results, weights)
    return FlaggedWallet(
        address=wallet,
        market_slug=candidate_info.get("top_market", ""),
        market_question=candidate_info.get("top_market_question", ""),
        confidence_score=score,
        confidence_tier=Confidence.from_score(score),
        filter_results=filter_results,
        total_volume_usd=float(candidate_info.get("total_volume_usd", 0)),
        pnl_usd=float(candidate_info.get("pnl_usd", 0)),
    )
