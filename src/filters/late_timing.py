from __future__ import annotations

from collections import defaultdict

from src.filters.base import BaseFilter
from src.models import FilterResult


class LateTimingFilter(BaseFilter):
    name = "late_timing"
    description = "Bet placed within N hours of market resolution"

    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        threshold_hours = self.settings.thresholds.late_bet_hours
        sql = self._sql("late_bets.sql")
        sql = sql.replace("{{wallets}}", self._format_wallet_list(wallets))
        sql = sql.replace("{{lookback_days}}", str(lookback_days))
        sql = sql.replace("{{max_hours_before_resolution}}", str(threshold_hours))

        rows = await self.client.run_sql(sql)

        # Group by wallet: take the most aggressive (closest-to-resolution) bet
        wallet_bets: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            wallet_bets[row["wallet"]].append(row)

        results: dict[str, FilterResult] = {}
        for wallet, bets in wallet_bets.items():
            closest = min(bets, key=lambda b: b.get("hours_before_resolution", 999))
            hours = closest.get("hours_before_resolution", 999)
            amount = float(closest.get("usd_collateral_amount", 0))
            triggered = hours <= threshold_hours
            # Score: closer to resolution = higher score
            sub_score = max(0.0, 1.0 - (hours / threshold_hours)) if triggered else 0.0
            results[wallet] = FilterResult(
                name=self.name,
                triggered=triggered,
                sub_score=sub_score,
                detail=f"Bet {hours:.0f}h before resolution (${amount:,.0f})" if triggered else "",
                data={
                    "hours_before_resolution": hours,
                    "amount_usd": amount,
                    "market": closest.get("event_name", ""),
                    "num_late_bets": len(bets),
                },
            )
        return results
