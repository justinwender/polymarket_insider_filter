from __future__ import annotations

from collections import defaultdict

from src.filters.base import BaseFilter
from src.models import FilterResult


class LiquidityRatioFilter(BaseFilter):
    name = "liquidity_ratio"
    description = "Bet size disproportionate to market liquidity"

    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        threshold = self.settings.thresholds.liquidity_ratio_threshold
        sql = self._sql("liquidity.sql")
        sql = sql.replace("{{wallets}}", self._format_wallet_list(wallets))
        sql = sql.replace("{{lookback_days}}", str(lookback_days))

        rows = await self.client.run_sql(sql)

        # Per wallet, take the highest ratio trade
        wallet_rows: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            wallet_rows[row["wallet"]].append(row)

        results: dict[str, FilterResult] = {}
        for wallet, trades in wallet_rows.items():
            best = max(
                trades,
                key=lambda t: float(t.get("size_to_volume_ratio", 0) or 0),
            )
            ratio = float(best.get("size_to_volume_ratio", 0) or 0)
            trade_size = float(best.get("trade_size_usd", 0))
            triggered = ratio >= threshold
            sub_score = min(1.0, ratio / (threshold * 5)) if triggered else 0.0
            results[wallet] = FilterResult(
                name=self.name,
                triggered=triggered,
                sub_score=sub_score,
                detail=f"Size/volume ratio: {ratio:.1%} (${trade_size:,.0f} trade)" if triggered else "",
                data={"ratio": ratio, "trade_size_usd": trade_size},
            )
        return results
