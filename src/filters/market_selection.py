from __future__ import annotations

from src.filters.base import BaseFilter
from src.models import FilterResult


class MarketSelectionFilter(BaseFilter):
    name = "binary_only"
    description = "Wallet exclusively trades high-stakes binary markets"

    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        sql = self._sql("market_profile.sql")
        sql = sql.replace("{{wallets}}", self._format_wallet_list(wallets))
        sql = sql.replace("{{lookback_days}}", str(lookback_days))
        sql = sql.replace("{{min_market_volume}}", str(self.settings.min_market_volume_usd))

        rows = await self.client.run_sql(sql)
        results: dict[str, FilterResult] = {}
        for row in rows:
            wallet = row["wallet"]
            ratio = float(row.get("binary_ratio", 0))
            total = int(row.get("total_trades", 0))
            triggered = ratio >= 0.95 and total >= 3
            sub_score = ratio if triggered else 0.0
            results[wallet] = FilterResult(
                name=self.name,
                triggered=triggered,
                sub_score=sub_score,
                detail=f"Binary-only: {ratio:.0%} of {total} trades" if triggered else "",
                data={"binary_ratio": ratio, "total_trades": total},
            )
        return results
