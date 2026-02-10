from __future__ import annotations

from src.filters.base import BaseFilter
from src.models import FilterResult


class ConcentratedFilter(BaseFilter):
    name = "concentrated"
    description = "Wallet trades in very few markets with large positions"

    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        max_markets = self.settings.thresholds.concentrated_max_markets
        min_volume = self.settings.thresholds.concentrated_min_volume_usd
        sql = self._sql("concentration.sql")
        sql = sql.replace("{{wallets}}", self._format_wallet_list(wallets))
        sql = sql.replace("{{lookback_days}}", str(lookback_days))

        rows = await self.client.run_sql(sql)
        results: dict[str, FilterResult] = {}
        for row in rows:
            wallet = row["wallet"]
            num_markets = int(row.get("num_markets", 0))
            volume = float(row.get("total_volume_usd", 0))
            triggered = num_markets <= max_markets and volume >= min_volume
            if triggered:
                sub_score = min(1.0, (1.0 / max(num_markets, 1)) * (volume / min_volume))
            else:
                sub_score = 0.0
            results[wallet] = FilterResult(
                name=self.name,
                triggered=triggered,
                sub_score=sub_score,
                detail=f"Concentrated: {num_markets} markets, ${volume:,.0f} volume" if triggered else "",
                data={"num_markets": num_markets, "volume_usd": volume},
            )
        return results
