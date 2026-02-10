from __future__ import annotations

from src.filters.base import BaseFilter
from src.models import FilterResult


class LargeFirstBetFilter(BaseFilter):
    name = "large_first_bet"
    description = "First Polymarket bet exceeds $N threshold"

    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        threshold = self.settings.thresholds.large_first_bet_usd
        sql = self._sql("first_bet.sql")
        sql = sql.replace("{{wallets}}", self._format_wallet_list(wallets))

        rows = await self.client.run_sql(sql)
        results: dict[str, FilterResult] = {}
        for row in rows:
            wallet = row["wallet"]
            amount = float(row.get("first_bet_usd", 0))
            triggered = amount >= threshold
            # Score scales logarithmically: $25k -> 0.5, $100k -> 0.8, $250k+ -> 1.0
            if triggered:
                import math
                ratio = amount / threshold
                sub_score = min(1.0, 0.5 + 0.5 * math.log10(max(ratio, 1)))
            else:
                sub_score = 0.0
            results[wallet] = FilterResult(
                name=self.name,
                triggered=triggered,
                sub_score=sub_score,
                detail=f"First bet: ${amount:,.0f}" if triggered else "",
                data={"first_bet_usd": amount, "market": row.get("first_bet_market", "")},
            )
        return results
