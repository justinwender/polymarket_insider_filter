from __future__ import annotations

from src.filters.base import BaseFilter
from src.models import FilterResult


class WinRateFilter(BaseFilter):
    name = "win_rate"
    description = "Abnormally high win rate on short-duration bets"

    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        threshold = self.settings.thresholds.win_rate_threshold
        min_bets = self.settings.thresholds.win_rate_min_bets
        sql = self._sql("win_rate.sql")
        sql = sql.replace("{{wallets}}", self._format_wallet_list(wallets))
        sql = sql.replace("{{lookback_days}}", str(lookback_days))

        rows = await self.client.run_sql(sql)
        results: dict[str, FilterResult] = {}
        for row in rows:
            wallet = row["wallet"]
            win_rate = float(row.get("win_rate", 0))
            total = int(row.get("total_short_bets", 0))
            wins = int(row.get("wins", 0))
            volume = float(row.get("total_volume_usd", 0))
            triggered = win_rate >= threshold and total >= min_bets
            # Score increases with win rate and sample size
            if triggered:
                rate_score = (win_rate - threshold) / (1.0 - threshold)
                # Bonus for more bets (more statistically significant)
                size_bonus = min(0.3, (total - min_bets) * 0.05)
                sub_score = min(1.0, rate_score + size_bonus)
            else:
                sub_score = 0.0
            results[wallet] = FilterResult(
                name=self.name,
                triggered=triggered,
                sub_score=sub_score,
                detail=f"Win rate: {win_rate:.0%} ({wins}/{total} short bets, ${volume:,.0f})" if triggered else "",
                data={
                    "win_rate": win_rate,
                    "total_short_bets": total,
                    "wins": wins,
                    "volume_usd": volume,
                },
            )
        return results
